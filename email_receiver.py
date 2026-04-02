"""
Temp Email Monitor - 临时邮箱监控工具

功能：
  - 自动创建 DuckMail 临时邮箱
  - 实时监控邮件并提取验证码
  - 记录邮箱账号信息

使用：
  python email_receiver.py

许可: MIT License
"""

import json
import os
import re
import time
import random
import string
import csv
from datetime import datetime

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# =================== 配置 ===================
# DuckMail API 配置
DUCKMAIL_API_BASE = "https://api.duckmail.sbs"
DUCKMAIL_API_KEY = ""  # 可选，私有域名时填写 dk_xxx

# 输出配置
OUTPUT_DIR = "saved_emails"  # 输出目录
EMAILS_JSON = os.path.join(OUTPUT_DIR, "received_emails.json")  # 邮件记录
SUCCESS_FILE = os.path.join(OUTPUT_DIR, "accounts.txt")  # 保存的账号
SUCCESS_CSV = os.path.join(OUTPUT_DIR, "accounts.csv")  # CSV 格式

# 网络配置
PROXY = ""  # HTTP/HTTPS 代理（可选），格式: "http://127.0.0.1:7890"


# =================== HTTP 会话 ===================
def create_session():
    """创建带重试策略的 HTTP 会话"""
    session = requests.Session()
    retry = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    if PROXY:
        session.proxies = {"http": PROXY, "https": PROXY}
    return session


def generate_random_password(length=16):
    """生成随机密码"""
    chars = string.ascii_letters + string.digits + "!@#$%"
    pwd = list(
        random.choice(string.ascii_uppercase)
        + random.choice(string.ascii_lowercase)
        + random.choice(string.digits)
        + random.choice("!@#$%")
        + "".join(random.choice(chars) for _ in range(length - 4))
    )
    random.shuffle(pwd)
    return "".join(pwd)


# =================== DuckMail 邮箱创建 ===================
def _get_duckmail_domains(session):
    """获取 DuckMail 可用域名列表"""
    headers = {"Accept": "application/json"}
    if DUCKMAIL_API_KEY:
        headers["Authorization"] = f"Bearer {DUCKMAIL_API_KEY}"
    try:
        res = session.get(f"{DUCKMAIL_API_BASE}/domains", headers=headers, timeout=10)
        if res.status_code == 200:
            members = res.json().get("hydra:member", [])
            return [m["domain"] for m in members if m.get("isVerified")]
    except Exception as e:
        print(f"  ⚠️ 获取域名列表失败: {e}")
    return ["duckmail.sbs"]


def create_temp_email(session):
    """通过 DuckMail API 创建临时邮箱账号，返回 (email, password, dm_token)"""
    print("📧 创建 DuckMail 临时邮箱...")
    
    # 生成随机用户名（10-14位字母+数字）
    name_len = random.randint(10, 14)
    name_chars = list(random.choices(string.ascii_lowercase, k=name_len))
    for _ in range(random.choice([1, 2])):
        pos = random.randint(2, len(name_chars) - 1)
        name_chars.insert(pos, random.choice(string.digits))
    username = "".join(name_chars)

    domains = _get_duckmail_domains(session)
    domain = random.choice(domains)
    email = f"{username}@{domain}"
    mail_password = generate_random_password()

    create_headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if DUCKMAIL_API_KEY:
        create_headers["Authorization"] = f"Bearer {DUCKMAIL_API_KEY}"

    try:
        # 创建邮箱账号
        res = session.post(
            f"{DUCKMAIL_API_BASE}/accounts",
            json={"address": email, "password": mail_password},
            headers=create_headers,
            timeout=15,
        )
        if res.status_code == 201:
            # 获取 token
            tok_res = session.post(
                f"{DUCKMAIL_API_BASE}/token",
                json={"address": email, "password": mail_password},
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                timeout=10,
            )
            if tok_res.status_code == 200:
                token = tok_res.json().get("token")
                if token:
                    print(f"  ✅ 邮箱: {email}")
                    print(f"  ✅ 密码: {mail_password}")
                    return email, mail_password, token
            print(f"  ❌ 获取 token 失败: {tok_res.status_code} {tok_res.text[:100]}")
        else:
            print(f"  ❌ 创建邮箱失败: {res.status_code} {res.text[:100]}")
    except Exception as e:
        print(f"  ❌ 异常: {e}")
    return None, None, None


# =================== DuckMail API ===================
def fetch_emails(session, email, dm_token):
    """获取 DuckMail 收件箱邮件列表（不含正文）"""
    try:
        res = session.get(
            f"{DUCKMAIL_API_BASE}/messages",
            headers={
                "Authorization": f"Bearer {dm_token}",
                "Accept": "application/json",
            },
            timeout=30,
        )
        if res.status_code == 200:
            return res.json().get("hydra:member", [])
    except Exception as e:
        print(f"  ❌ 获取邮件列表失败: {e}")
    return []


def fetch_email_body(session, msg_id, dm_token):
    """获取 DuckMail 邮件详情（含 text/html 正文）"""
    try:
        res = session.get(
            f"{DUCKMAIL_API_BASE}/messages/{msg_id}",
            headers={
                "Authorization": f"Bearer {dm_token}",
                "Accept": "application/json",
            },
            timeout=30,
        )
        if res.status_code == 200:
            detail = res.json()
            # 优先返回 text，其次拼接 html
            return detail.get("text") or "".join(detail.get("html", []))
    except Exception as e:
        print(f"  ❌ 获取邮件详情失败: {e}")
    return ""


def extract_verification_code(content):
    """从邮件内容提取验证码（支持6位或8位数字）"""
    if not content:
        return None
    
    # 策略1：GitHub 8位验证码（launch code）
    # 匹配 "code below:" 或 "launch code" 后面的8位数字
    m = re.search(r"(?:code below:|launch code)[:\s]*\n+\s*(\d{8})", content, re.IGNORECASE)
    if m:
        return m.group(1)
    
    # 策略2：通用8位验证码
    m = re.search(r"(?<![#&\d])\b(\d{8})\b(?!\d)", content)
    if m:
        code = m.group(1)
        # 排除常见的非验证码数字（如日期、端口号等）
        if code not in ["20260402", "19700101", "99999999", "00000000"]:
            return code
    
    # 策略3：HTML body 样式匹配（6位）
    m = re.search(
        r"background-color:\s*#F3F3F3[^>]*>[\s\S]*?(\d{6})[\s\S]*?</p>", content
    )
    if m:
        return m.group(1)
    
    # 策略4：Subject 中的6位验证码
    m = re.search(r"Subject:.*?(\d{6})", content)
    if m and m.group(1) != "177010":
        return m.group(1)
    
    # 策略5：通用6位验证码
    for pat in [r">\s*(\d{6})\s*<", r"(?<![#&\d])\b(\d{6})\b(?!\d)"]:
        for code in re.findall(pat, content):
            if code != "177010":
                return code
    
    return None


# =================== 账号记录 ===================
def save_account(email, email_password, username=None, service="", notes=""):
    """保存账号信息"""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # 保存到 txt 文件
    with open(SUCCESS_FILE, "a", encoding="utf-8") as f:
        line_parts = [email, email_password]
        if username:
            line_parts.append(username)
        if service:
            line_parts.append(service)
        line = ":".join(line_parts)
        comment = f" # {timestamp}"
        if notes:
            comment += f" {notes}"
        f.write(f"{line}{comment}\n")
    
    # 保存到 CSV 文件
    file_exists = os.path.exists(SUCCESS_CSV)
    with open(SUCCESS_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["email", "email_password", "username", "service", "timestamp", "notes"])
        writer.writerow([email, email_password, username or "", service or "", timestamp, notes])
    
    print(f"  ✅ 账号已记录到 {SUCCESS_FILE}")


# =================== 邮件监控 ===================
def monitor_email(email, email_password, dm_token, poll_interval=5, duration=600):
    """
    监控邮箱并等待用户完成注册
    
    参数:
        email: 邮箱地址
        email_password: 邮箱密码
        dm_token: DuckMail Bearer token
        poll_interval: 轮询间隔（秒）
        duration: 监控时长（秒），0 表示无限循环
    """
    print(f"\n{'='*60}")
    print(f"📧 邮箱: {email}")
    print(f"🔑 密码: {email_password}")
    print(f"{'='*60}")
    print(f"\n💡 使用此邮箱进行注册")
    print(f"💡 验证码会自动显示")
    print(f"💡 注册成功后输入 's' 保存账号信息\n")
    print(f"⏱️  轮询间隔: {poll_interval}s | 最大监控时长: {duration}s (0=无限)")
    print(f"💾 邮件保存到: {OUTPUT_DIR}/\n")
    
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    session = create_session()
    
    # 记录已处理的邮件 ID
    processed_ids = set()
    
    # 加载历史记录
    all_emails = []
    if os.path.exists(EMAILS_JSON):
        try:
            with open(EMAILS_JSON, "r", encoding="utf-8") as f:
                all_emails = json.load(f)
                processed_ids = {e["id"] for e in all_emails}
        except Exception:
            pass
    
    start_time = time.time()
    poll_count = 0
    account_saved = False
    
    try:
        while True:
            poll_count += 1
            elapsed = time.time() - start_time
            
            # 检查是否超时
            if duration > 0 and elapsed >= duration:
                print(f"\n⏰ 监控时长已到 ({duration}s)")
                if not account_saved:
                    print("⚠️ 未确认注册成功，邮箱信息未保存")
                break
            
            print(f"\n[轮询 {poll_count}] 已运行 {elapsed:.0f}s")
            
            # 获取邮件列表
            emails = fetch_emails(session, email, dm_token)
            
            if not emails:
                print(f"  📭 暂无新邮件")
            else:
                print(f"  � 收件箱: {len(emails)} 封邮件")
                
                # 处理新邮件
                for item in emails:
                    if not isinstance(item, dict):
                        continue
                    
                    msg_id = item.get("id")
                    if msg_id in processed_ids:
                        continue
                    
                    # 新邮件
                    processed_ids.add(msg_id)
                    
                    subject = item.get("subject", "无标题")
                    from_addr = (item.get("from") or {}).get("address", "未知")
                    received_at = item.get("receivedAt", "")
                    
                    print(f"\n  📩 新邮件:")
                    print(f"    发件人: {from_addr}")
                    print(f"    主题: {subject}")
                    
                    # 获取邮件正文
                    content = fetch_email_body(session, msg_id, dm_token)
                    
                    # 提取验证码
                    code = extract_verification_code(content)
                    if code:
                        print(f"\n    {'='*50}")
                        print(f"    🔢 验证码: {code}")
                        print(f"    {'='*50}")
                        print(f"    ⚠️  请在注册页面输入此验证码\n")
                    
                    # 显示邮件内容（完整显示，不截断）
                    if content:
                        print(f"    📄 邮件内容:")
                        print(f"    {'-'*50}")
                        # 每行缩进显示
                        for line in content.split('\n')[:30]:  # 最多显示前30行
                            print(f"    {line}")
                        if len(content.split('\n')) > 30:
                            print(f"    ... (共 {len(content.split('\n'))} 行)")
                        print(f"    {'-'*50}")
                        print(f"    内容长度: {len(content)} 字符\n")
                    
                    # 保存邮件数据
                    email_data = {
                        "id": msg_id,
                        "from": from_addr,
                        "subject": subject,
                        "received_at": received_at,
                        "verification_code": code,
                        "content_preview": content[:500] if content else "",  # 增加到500字符
                        "processed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    }
                    all_emails.append(email_data)
                    
                    # 保存完整正文
                    if content:
                        safe_id = msg_id.replace("/", "_")
                        content_file = os.path.join(OUTPUT_DIR, f"{safe_id}.txt")
                        with open(content_file, "w", encoding="utf-8") as f:
                            f.write(f"发件人: {from_addr}\n")
                            f.write(f"主题: {subject}\n")
                            f.write(f"时间: {received_at}\n")
                            if code:
                                f.write(f"验证码: {code}\n")
                            f.write(f"\n{'='*60}\n\n")
                            f.write(content)
                
                # 更新 JSON 记录
                with open(EMAILS_JSON, "w", encoding="utf-8") as f:
                    json.dump(all_emails, f, ensure_ascii=False, indent=2)
            
            # 提示用户（简化为阻塞式输入，更可靠）
            print(f"\n💬 注册完成了吗？")
            print(f"   输入 's' 保存账号 | 输入 'q' 退出不保存 | 直接回车继续监控")
            
            try:
                user_input = input(">>> ").strip().lower()
                
                if user_input == 's':
                    print()
                    username = input("请输入用户名（可选，直接回车跳过）: ").strip()
                    service = input("注册的服务名称（如 GitHub, Twitter 等，可选）: ").strip()
                    notes = input("备注信息（可选）: ").strip()
                    save_account(email, email_password, username, service, notes)
                    account_saved = True
                    print("\n✅ 账号信息已保存！")
                    break
                elif user_input == 'q':
                    print("\n⚠️ 退出监控，账号信息未保存")
                    break
                elif user_input == '':
                    # 回车继续监控
                    continue
                else:
                    print(f"  ⚠️ 未知命令: '{user_input}'，继续监控...")
            except EOFError:
                # Ctrl+D 或输入流结束
                print("\n⚠️ 输入中断，继续监控...")
                time.sleep(poll_interval)
    
    except KeyboardInterrupt:
        print(f"\n\n⚠️ 用户中断监控")
        if not account_saved:
            save_choice = input("\n是否保存账号信息？(y/n): ").strip().lower()
            if save_choice == 'y':
                username = input("请输入用户名（可选）: ").strip()
                service = input("注册的服务名称（可选）: ").strip()
                notes = input("备注信息（可选）: ").strip()
                save_account(email, email_password, username, service, notes)
                print("✅ 账号信息已保存")
    except Exception as e:
        print(f"\n\n❌ 监控异常: {e}")
        import traceback
        traceback.print_exc()
    
    print(f"\n📊 监控统计:")
    print(f"  总邮件数: {len(all_emails)}")
    print(f"  轮询次数: {poll_count}")
    print(f"  运行时长: {time.time() - start_time:.0f}s")
    
    return account_saved


# =================== 主入口 ===================
if __name__ == "__main__":
    import sys
    
    print("=" * 60)
    print("临时邮箱监控工具")
    print("=" * 60)
    print("\n功能：自动创建临时邮箱 → 监控验证码 → 记录账号信息\n")
    
    session = create_session()
    
    # 模式选择
    print("请选择模式:")
    print("  1. 自动创建新邮箱（推荐）")
    print("  2. 使用已有的 DuckMail 邮箱")
    
    mode = input("\n选择 (1/2) [默认1]: ").strip() or "1"
    
    if mode == "1":
        # 自动创建邮箱
        email, email_password, dm_token = create_temp_email(session)
        if not email:
            print("❌ 创建邮箱失败")
            sys.exit(1)
    else:
        # 手动输入已有的 DuckMail 邮箱
        print("\n请输入已有的 DuckMail 邮箱信息:")
        email = input("邮箱地址: ").strip()
        email_password = input("邮箱密码: ").strip()
        dm_token = input("DuckMail Token: ").strip()
        
        if not email or not dm_token:
            print("❌ 邮箱地址和 Token 不能为空")
            sys.exit(1)
    
    # 配置监控参数
    try:
        poll_interval = int(input("\n轮询间隔(秒) [默认5]: ").strip() or "5")
    except ValueError:
        poll_interval = 5
    
    try:
        duration = int(input("最大监控时长(秒) [默认600]: ").strip() or "600")
    except ValueError:
        duration = 600
    
    # 开始监控
    monitor_email(email, email_password, dm_token, poll_interval, duration)
