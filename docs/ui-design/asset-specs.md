# 素材规范

| 素材 | 规格 | 落盘位置 |
|---|---|---|
| 专家 / 专家团头像 | PNG（推荐）或 JPG，512×512 px 正方形，单张 ≤500KB，统一插画风格 | `avatars/<name>.png`，`plugin.json.avatar` 相对路径引用 |
| 专家团成员头像 | 同上，每个成员一张 | `avatars/<member-id>.png`，在 `members[].avatar` 引用 |
| Buddy 应用 icon | 16×16 设计格，线宽 1.2px，有断口，圆角平滑 | 开放平台配置页上传 |
| 专家页精选场景背景图 | 792×240 px，纯色图 + 右侧插图，日间 / 夜间两套 | 开放平台市场配置上传 |

本机可用 `qlmanage -t -s 512 -o <outdir> <input.svg>` 把 SVG 转成 512×512 PNG；用 `sips -g pixelWidth -g pixelHeight` 核对尺寸。
