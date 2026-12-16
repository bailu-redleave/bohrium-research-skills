# 系列图素材与风格统一

版本 2.3.0 · MIT

从参考样式提取色板、字体、字号、线宽、圆角和图标映射，就地统一可编辑 SVG 系列图，或基于锚点锁定的提示词包指导宿主图像工具生成/替换一致的系列图稿，并产出可复用的样式与素材配置。

## 离线示例与自测

在技能根目录运行以下命令（Windows 可用 `python` 替换 `python3`）。示例会在外部新目录运行，不修改原始输入：

```bash
python3 -B examples/run_demo.py ../demo-05
python3 -B -m unittest discover -s tests -v
```

## 本版核心升级（v2.3.0）

- **默认非阻断交付**：`SKILL.md` 默认执行非阻断 `build`（始终完整落盘交付图稿、可复用配置、`validation.json` 与 `result.json`），保留 `--strict` 供批处理场景按需启用。
- **嵌套样式与全维偏差画像**：`init` 自动提升 `style.json` 中的 `typography.font_family`、`geometry.stroke_width_px` 与 `geometry.rect_border_radius_px`，并完整画像各 SVG 的 `font_sizes`、`border_radii`、`off_palette` 与无文字 `<g>` 图标槽位，同时自动生成 `/app/work/series-prompt-pack.md`。
- **相对素材解析与契约镜像**：`bind()` 支持解析与主图同目录的相对素材路径；`bundle()` 自动产出 `series-style-guide.md` 并支持任意契约目录/嵌套图稿路径镜像，同时继续拦截未登记旧文件。
- **可视化联图与源哈希审计**：`series_contact_sheet.png` 在每张缩略图标题栏直接绘制前景主色块与底色 hex；恢复 `text_clip_warnings` 文本出界告警；`series-manifest.json` 同步记录 `reference_raster` 与 `image_requests` 源图哈希，确保纯位图任务也可通过 `verify_series_style.py --input-dir`。

依赖：Python 3.9+、Pillow；SVG 预览优先使用 `resvg-py`、`rsvg-convert` 或 `CairoSVG`，回退至 `PyMuPDF`。

执行流程见 [SKILL.md](SKILL.md)，复核方法见 [复核指南](REVIEWER_GUIDE.md)，修订历史见 [references/revision-notes.md](references/revision-notes.md)。
