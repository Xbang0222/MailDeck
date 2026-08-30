<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./ant-design-pro/public/logo-dark.svg">
    <img src="./ant-design-pro/public/logo-light.svg" width="88" height="88" alt="MailDeck">
  </picture>
</p>

# MailDeck

[简体中文](./README.md)

MailDeck is a self-hosted manager focused on bulk Microsoft mailbox import, global search, and mail reading. Groups and tags remain optional: creating a group is never required before an account can be found.

> MailDeck currently reads and manages mail only. It does not send mail and does not require the `Mail.Send` permission.

## Features

- Field-based bulk import: `email`, `password`, `client_id`, and `refresh_token`
- Paste or file import, preview, per-line validation, and duplicate handling
- Global account search, including ungrouped accounts and accounts outside the current page
- Optional groups, tags, account status, and notes
- Microsoft Graph first, with IMAP fallback when the account also has IMAP consent
- Manual refresh and polling for new mail, plus inbox, junk, and message detail views
- Responsive layouts for small laptops, tablets, and phones
- Persistent light and dark themes

The default format is one account per line:

```text
email----password----client_id----refresh_token
```

The password may be empty. Email, Client ID, and Refresh Token are required. Choose a group during import or leave it blank to use the default group. Overwrite import never converts an existing IMAP account into a Microsoft account.

## Deployment

Docker, Git, and OpenSSL are required.

```bash
git clone https://github.com/Xbang0222/MailDeck.git
cd MailDeck
cp .env.example .env
```

Generate a stable encryption secret:

```bash
openssl rand -hex 32
```

Write the generated value to `SECRET_KEY` in `.env`, replace `LOGIN_PASSWORD`, then start the service:

```bash
docker compose up -d --build
```

Open `http://your-server:5001`; change the host port with `APP_PORT` in `.env`. Use an HTTPS reverse proxy in production. Only set `PROXY_FIX_ENABLED=true` when that proxy is the service's sole trusted ingress, and list its IP/CIDR in `TRUSTED_PROXIES`.

## Data safety

- `SECRET_KEY` derives the credential encryption key and must remain stable. Changing it makes existing encrypted credentials unreadable.
- Password and token fields are encrypted before storage; the SQLite database file itself is not fully encrypted.
- While editing an account, a signed-in user may view the saved mailbox password in the password field. The read endpoint requires the session and CSRF checks, returns only the credential used by that account (never the refresh token), and is marked non-cacheable.
- Never commit `.env`, `data/`, database backups, or account exports. Exported files contain sensitive credentials.
- Back up `data/` and retain the current `SECRET_KEY` before upgrades or migrations.
- The default requests `offline_access`, `openid`, `profile`, and the delegated Microsoft Graph permissions `Mail.Read` and `User.Read`. Select the IMAP preset in the token tool only when IMAP fallback is required. Neither mode needs `Mail.Send`.

## Development

The frontend lives in `ant-design-pro/` and requires Node.js 22 or newer:

```bash
cd ant-design-pro
npm ci
npx max setup
npm run tsc
npm test
npm run build
```

The backend uses Flask and SQLite; its entry point is `web_outlook_app.py`.

## Attribution and license

MailDeck is a derivative of [ZeroPointSix/outlookEmailPlus](https://github.com/ZeroPointSix/outlookEmailPlus). Original attribution is retained, and MailDeck remains available under the [Apache License 2.0](./LICENSE).
