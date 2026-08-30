# MailDeck 品牌资源

- 最终矢量图标：`ant-design-pro/public/logo.svg`
- 明暗主题：`logo-light.svg`、`logo-dark.svg`
- PWA / favicon：`ant-design-pro/public/icons/`、`favicon.ico`
- `generated/maildeck-icon-master.png` 是生成图标时保留的透明母版，不在运行时加载。

图形固定为叠放卡片前的简化信封；主色为蓝色，强调色为青色。修改矢量源后，应同步重导 PNG 和 ICO，并在 16、32、128、192、512 像素下检查辨识度。

`icon-maskable-192x192.png` 和 `icon-maskable-512x512.png` 是独立的 PWA maskable 图标：使用现有浅色背景，主体保持在中央安全区内，不能直接复用透明的 `purpose: any` 图标。
