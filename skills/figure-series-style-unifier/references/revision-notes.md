# 本地修订说明

## 2.2.0

复用同一图标时分别检查两个槽位、箭头和颜色。显式登记的新增位图必须经过当前文件的目视复核。文件或解码像素与已登记参考图、自动预览相同时，不能作为新图验收。

## 2.2.1

流程图可保留静态 PNG 和 JPEG 原文件字节及宽高比。文字和箭头仍可编辑。遇到动图、全透明图或待确认的旋转方向时，保留复核提示。

## 2.2.2

重复构建时，按 `series-manifest.json` 中的 `generated_figures` 和 `declared_figures` 核对新图与明确沿用的图。漏建的必交图或交付目录里未登记的文件会列在 `work/delivery-gaps.json`，原文件保留。`required_files` 支持路径字符串和带 `path` 的对象。

## 2.2.3

在同一输出目录重新初始化后，先前清单会归档到工作目录，重新构建后才能通过验收。验收命令加 `--input-dir` 可核对已记录的源 SVG、所用图标、面板计划与输入目录内的工单。省略该选项时仅检查交付目录。

## 2.3.0

1. 移除 `SKILL.md` 默认构建命令中的 `--strict`（保留 CLI `--strict` 参数供批处理使用），并将 SVG 矢量轨道置于优先位置，避免误导纯 SVG 案例走位图复核回路。
2. `init` 自动提升 `style.json` 的 `geometry.stroke_width_px` 与 `geometry.rect_border_radius_px`，补充画像 SVG `font_sizes`、`border_radii` 与通用无文字 `<g>` 图标槽位，自动解析 `assets_map.json` 相对路径，并恢复自动生成 `/app/work/series-prompt-pack.md`。
3. `harmonize()` 与 `series_delivery.align()` 原生支持嵌套 `geometry` 字段；`bind()` 支持解析与主图同目录的相对素材路径（保持严格路径越界拦截）。
4. `build` 恢复 `text_clip_warnings` 文本出界告警与 `series_contact_sheet.png` 色块/底色可视化标注，默认生成 `series-style-guide.md`，泛化契约目录与嵌套图稿路径镜像，并将 `reference_raster` 与 `image_requests` 素材纳入 `series-manifest.json["inputs"]` 以支持纯位图任务运行 `verify_series_style.py --input-dir`。
