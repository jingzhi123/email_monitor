# Temp Email Monitor

临时邮箱监控工具 - 自动创建邮箱，监控验证码，记录账号信息。

## 功能

- 自动创建 DuckMail 临时邮箱
- 实时监控邮件并提取验证码（支持6位/8位）
- 只保存确认成功的账号
- 支持 TXT 和 CSV 两种格式
- 适用于任何需要邮箱验证的网站（GitHub, Twitter, Discord 等）

## 安装

```bash
pip install -r requirements.txt
```

## 使用

```bash
python email_receiver.py
```

或使用快速启动脚本（Windows）：
```bash
run.bat
```

### 流程

1. 运行程序 → 自动创建临时邮箱
2. 使用邮箱注册任意网站
3. 程序自动显示验证码
4. 完成注册后输入 `s` 保存账号

### 命令

- `s` + 回车：保存账号并退出
- `q` + 回车：退出不保存
- 直接回车：继续监控

## 输出文件

```
saved_emails/
├── accounts.txt             # 邮箱:密码:用户名:服务
├── accounts.csv             # CSV 格式
└── received_emails.json     # 邮件记录
```

### 账号文件格式

**accounts.txt**
```
email@example.com:password123:username:GitHub # 2026-04-02 10:30:00 注册成功
email2@example.com:pass456:user2:Twitter # 2026-04-02 11:00:00
```

**accounts.csv**
```csv
email,email_password,username,service,timestamp,notes
email@example.com,password123,username,GitHub,2026-04-02 10:30:00,注册成功
```

## 配置

编辑 `email_receiver.py` 顶部：

```python
DUCKMAIL_API_BASE = "https://api.duckmail.sbs"
OUTPUT_DIR = "saved_emails"
PROXY = ""  # 可选，格式: "http://127.0.0.1:7890"
```

## 使用场景

- GitHub 账号注册
- Twitter/X 账号注册
- Discord 账号注册
- 各类需要邮箱验证的网站
- 测试邮件功能
- 避免使用真实邮箱

## 常见问题

**Q: 支持哪些网站？**  
A: 支持所有需要邮箱验证的网站，自动识别6位和8位验证码。

**Q: 可以使用其他邮箱服务吗？**  
A: 目前只支持 DuckMail 临时邮箱服务。

**Q: 邮箱会过期吗？**  
A: DuckMail 临时邮箱通常保留几天到几周，建议及时完成注册。

**Q: 可以批量注册吗？**  
A: 可以，多次运行程序，每次创建新邮箱，所有账号会保存到同一个文件。

**Q: 如何获取已有邮箱的 Token？**  
A: 使用 DuckMail API：
```bash
curl -X POST https://api.duckmail.sbs/token \
  -H "Content-Type: application/json" \
  -d '{"address":"your@duckmail.sbs","password":"your_password"}'
```

## License

MIT License
