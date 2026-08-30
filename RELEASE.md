# MailDeck 发布说明

本文档只描述 MailDeck 当前唯一支持的发布路径：一个 Docker 镜像、一个 SPA 前端、一个 GitHub Release 流程。

## 版本规则

- 应用版本位于 `outlook_web/__init__.py` 的 `__version__`。
- 发布标签使用 `vX.Y.Z`，并且必须与应用版本一致。
- `CHANGELOG.md` 必须包含对应标题：`## [vX.Y.Z] - YYYY-MM-DD`。

本地检查标签内容：

```bash
GITHUB_REF=refs/tags/vX.Y.Z python3 scripts/check_release_version.py
```

## CI 发布

`.github/workflows/docker-build-push.yml` 会在 `main`、`dev` 或版本标签变更时运行质量门禁，并构建多架构 MailDeck 镜像：

```text
ghcr.io/xbang0222/maildeck:latest
ghcr.io/xbang0222/maildeck:vX.Y.Z
```

当前只发布 GHCR 镜像，不再维护旧前端、旧镜像、Watchtower、浏览器扩展、Daytona 快照或临时邮箱插件的发布流程。

推送正式版本：

```bash
git push origin main
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z
```

版本标签会按顺序触发：

1. Python 质量、安全和测试门禁。
2. Docker `linux/amd64` 与 `linux/arm64` 构建并推送。
3. 镜像成功发布后，才从 `CHANGELOG.md` 对应章节创建 GitHub Release。

## 部署与回滚

生产部署建议固定到明确版本标签，而不是长期使用 `latest`：

```yaml
services:
  maildeck:
    image: ghcr.io/xbang0222/maildeck:vX.Y.Z
```

回滚时将镜像标签改为已验证的旧版本，保留 `data/` 和原有 `SECRET_KEY`，然后执行：

```bash
docker compose pull maildeck
docker compose up -d maildeck
```

不要更换 `SECRET_KEY`，否则历史加密凭据无法解密。

## 发布前检查

- `git status` 干净，版本号、标签和 CHANGELOG 一致。
- 前端 `npm run tsc`、`npm test`、`npm run build` 通过。
- 后端语法检查和发布门禁通过。
- 已备份生产 `data/`，并确认数据库与 `SECRET_KEY` 可恢复。
- 发布后检查 `/healthz`、登录、账号搜索、收件和 API 读信。
