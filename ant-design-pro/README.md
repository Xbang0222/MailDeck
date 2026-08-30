# MailDeck Web

[简体中文](./README.zh-CN.md)

This directory contains MailDeck's React single-page frontend. It is built with Umi Max, React, Ant Design, and Pro Components, then served by the Flask application from the same origin.

## Product scope

- Overview of account, verification-code, and mail activity
- Global mailbox reading and search
- Microsoft account import, grouping, tags, status, and notes
- Refresh history, settings, audit logs, and the OAuth Token tool
- Responsive layouts with persistent light and dark themes
- Simplified Chinese product UI

MailDeck is receive-only. The UI does not provide mail sending, temporary-mail, mailbox-pool, or plugin-management features.

## Development

Node.js 22 or newer is required.

```bash
npm ci
npx max setup
npm run dev
```

The development server proxies `/api/`, `/login`, `/logout`, `/img/`, `/healthz`, and the Token tool callback to Flask at `http://127.0.0.1:5000`.

Before handing off a frontend change, run:

```bash
npm run tsc
npm test
npm run build
```

## Deployment

`npm run build` writes the production bundle to `dist/`. The Flask deployment packages that bundle and serves it under the same origin as the API; the frontend does not require a separate public service.

Brand assets live in `public/`:

- `logo-light.svg` and `logo-dark.svg` are selected explicitly by the application theme for both the interface and SVG favicon.
- `logo.svg` remains a browser-color-scheme-aware generic asset.
- `favicon.ico`, `icons/`, and `manifest.json` cover browser and installed-app surfaces.

Never put mailbox credentials, Refresh Tokens, exported accounts, or real user data in frontend fixtures, screenshots, or committed files.
