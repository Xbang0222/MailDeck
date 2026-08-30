# Changelog

MailDeck 的重要变更记录在此。分叉前的历史请查看[上游项目](https://github.com/ZeroPointSix/outlookEmailPlus/blob/main/CHANGELOG.md)。

## [v0.1.0] - 2026-08-30

- 聚焦 Microsoft 邮箱的字段化批量导入、全局搜索、分组与收件管理。
- 搜索不再要求先选择或创建分组，服务端分页可命中未分组账号。
- 重做小屏电脑、平板和手机布局，补齐浅色、深色主题及对应品牌图标。
- 移除注册邮箱池、临时邮箱、插件、旧版前端和旧镜像发布链路。
- 生产镜像仅运行 Flask/Gunicorn 与已构建 SPA，默认单 worker 多线程。
