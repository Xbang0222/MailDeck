<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./ant-design-pro/public/logo-dark.svg">
    <img src="./ant-design-pro/public/logo-light.svg" width="88" height="88" alt="MailDeck">
  </picture>
</p>

# MailDeck

[English](./README.en.md)

MailDeck 是一个专注于微软邮箱批量导入、搜索和收件的自托管管理器。它保留分组与标签，但不会要求先创建分组才能找到邮箱。

> 当前版本只读取和管理邮件，不支持发信，也不需要 `Mail.Send` 权限。

## 功能

- 按字段批量导入：`email`、`password`、`client_id`、`refresh_token`
- 支持粘贴或文件导入、导入预览、逐行错误提示和重复项处理
- 全局搜索全部邮箱，包括未分组邮箱和未出现在当前分页中的邮箱
- 分组、标签、账号状态和备注管理
- Microsoft Graph 优先收件；账号另有 IMAP 授权时可回退到 IMAP
- 手动刷新和轮询监听新邮件，查看收件箱、垃圾邮件与邮件详情
- 响应式界面，支持小屏电脑、平板和手机
- 浅色、深色主题，并记住用户选择

默认导入格式如下，每行一个账号：

```text
email----password----client_id----refresh_token
```

密码可以为空；邮箱、Client ID 和 Refresh Token 为必填字段。导入时可以选择分组，留空则进入默认分组；覆盖导入不会把同邮箱的 IMAP 账号强制转换为 Microsoft 账号。

## 部署

需要 Docker、Git 和 OpenSSL。

```bash
git clone https://github.com/Xbang0222/MailDeck.git
cd MailDeck
cp .env.example .env
```

生成稳定的加密密钥：

```bash
openssl rand -hex 32
```

把生成值写入 `.env` 的 `SECRET_KEY`，同时修改 `LOGIN_PASSWORD`，然后启动：

```bash
docker compose up -d --build
```

打开 `http://服务器地址:5001`；可通过 `.env` 的 `APP_PORT` 修改宿主机端口。生产环境建议使用 HTTPS 反向代理。只有代理是服务唯一可信入口时，才设置 `PROXY_FIX_ENABLED=true`，并将代理 IP/CIDR 写入 `TRUSTED_PROXIES`。

## 数据安全

- `SECRET_KEY` 用于派生凭据加密密钥，必须长期保持不变；修改后旧凭据将无法解密。
- 密码和 Token 字段会加密后写入数据库，但 SQLite 文件本身不是整库加密。
- 账号编辑时，已登录用户可在密码框中查看当前账号密码；读取接口要求会话和 CSRF 校验，仅返回当前账号实际使用的密码字段，不返回 Refresh Token，且禁止缓存。
- 不要提交 `.env`、`data/`、数据库备份或账号导出文件；导出文件包含敏感凭据。
- 升级或迁移前请备份 `data/`，并妥善保存当前 `SECRET_KEY`。
- 默认申请 `offline_access`、`openid`、`profile` 以及 Microsoft Graph 的 `Mail.Read`、`User.Read` 委托权限；如确需 IMAP 回退，请在 Token 工具中改选 IMAP 授权。两者都不需要 `Mail.Send`。

## 开发

前端位于 `ant-design-pro/`，需要 Node.js 22 或更高版本：

```bash
cd ant-design-pro
npm ci
npx max setup
npm run tsc
npm test
npm run build
```

后端为 Flask + SQLite，应用入口为 `web_outlook_app.py`。

## 来源与许可

MailDeck 基于 [ZeroPointSix/outlookEmailPlus](https://github.com/ZeroPointSix/outlookEmailPlus) 二次开发。原项目版权和归属保留，MailDeck 继续遵循 [Apache License 2.0](./LICENSE)。
