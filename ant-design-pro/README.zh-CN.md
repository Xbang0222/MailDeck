# MailDeck 前端

[English](./README.md)

本目录是 MailDeck 的 React 单页前端，使用 Umi Max、React、Ant Design 与 Pro Components 构建，生产环境由 Flask 同域提供静态资源与 API。

## 产品范围

- 账号、验证码与收件活动概览
- 全局邮箱阅读和搜索
- 微软邮箱导入、分组、标签、状态与备注
- 刷新日志、系统设置、审计日志与 OAuth Token 工具
- 响应式布局，并持久保存浅色或深色主题
- 简体中文产品界面

MailDeck 当前只收件，不提供发信、临时邮箱、邮箱池或插件管理功能。

## 本地开发

需要 Node.js 22 或更高版本。

```bash
npm ci
npx max setup
npm run dev
```

开发服务器会把 `/api/`、`/login`、`/logout`、`/img/`、`/healthz` 和 Token 工具回调代理到 `http://127.0.0.1:5000` 的 Flask 服务。

交付前执行：

```bash
npm run tsc
npm test
npm run build
```

## 部署与品牌资源

`npm run build` 将生产资源写入 `dist/`。Flask 部署会打包这份构建并与 API 同域提供，前端不需要单独暴露一个公网服务。

品牌资源位于 `public/`：

- `logo-light.svg` 与 `logo-dark.svg` 由应用按主题显式切换，并同步用于界面与 SVG favicon。
- `logo.svg` 保留为跟随浏览器颜色偏好的通用资源。
- `favicon.ico`、`icons/` 与 `manifest.json` 覆盖浏览器及安装应用场景。

不要把邮箱密码、Refresh Token、账号导出文件或真实用户数据放进前端测试数据、截图或提交内容。
