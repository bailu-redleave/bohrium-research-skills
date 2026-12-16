---
name: figure-series-style-unifier
description: 统一科研系列图的素材、术语、配色和版式。可按参考图调用生图模型增补或替换图稿，也可就地整理可编辑 SVG，交付实际图稿和可复用的素材映射。
license: MIT
metadata:
  version: "2.2.4"
  compatibility: "Python 3.9+ and Pillow. Prefer resvg-py, rsvg-convert or CairoSVG for SVG previews. Bitmap generation requires the host image tool."
---

# 系列图素材与风格统一

先确认原图承担的科学含义。逐图列出必须保留的对象和数量、箭头起止点、图例对应关系、数值、单位、误差、颜色含义及允许改动。若只替换一图，其他图用于核对，不重复生成。

## 1. 盘点并确定参照

从工单、`case.json` 和 `task.md` 读出交付文件、尺寸、语言及可用素材。只读输入，把临时文件写入工作目录。以下命令使用平台目录，其他环境按实际位置替换。

```bash
S=/skills/weekly-skill/scripts/series_style_engine.py
python3 -B "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
```

首次把 `series-spec.starter.json` 另存为 `series-spec.json`，在副本上填写规格。读 `corpus-digest.md` 和 `material-index.json`，打开参考图、目标图和指定图标。先看明确指定的风格表，再从认可的参考图补全缺项。定量色标、组别颜色和警示色保持原义。

- 在 `style_tokens` 填主字体 `font_family`、分角色色板 `palette` 和必要的线宽。用 `color_remapping` 按原色逐项指定替换，保留透明、无填充、虚线和零宽线条。
- 用 `assets_map` 记录对象、源素材路径、使用面板和数量。图标、底图和临时预览都不算新增图。
- 核对 `terms.csv` 的 `canonical_term` 和 `deprecated_variants`。别名可以用竖线分隔。数量后的 J、mW、MW 与变量分开判断。冲突、上下标或独立定位的文字段留给逐项复核。

## 2. 需要画新内容时调用图像工具

工单要求重绘或补图时，先查看可用的图像工具和平台资源。给出原图、指定素材和修改范围，每次只处理一个面板。选用[栅格参考图与图像工具](references/domain-rules.md)中的请求格式。

1. 用 `reference_raster` 指明参照，用 `image_requests` 写明成品名、比例、改动与保护对象。
2. 将实际成图放在输出目录，登记到 `delivered_figures`。只处理位图时，`target_svgs` 设为空列表。
3. 放大核对数值、箭头、遮挡、边缘和标签。按实际图像写入 `review.sha256` 与 `review.observations`。换图后重新复核。
4. 有明确区域、方向或尺寸要求时，用 `raster_checks` 记录像素边界。按原图核对定量颜色和图例。

工具不可用时保留待补图清单并说明缺口。提示词、旧图和输入缩略图不能充当新面板。

## 3. 处理可编辑矢量图

- 在 `target_svgs` 明列本轮全部待绘主图。每个素材槽位只绑定一次。静态 PNG、JPEG 可按原字节等比嵌入，周边文字和连线仍可编辑。
- 用 `asset_bindings` 绑定源文件与槽位。保留坐标、视口、组变换、公式基线、数量和绘制顺序。字号、描边和圆角按授权范围修改。
- 只有工单明确给出全部节点、标签、素材与连接时才填写 `panel_plan`。线性面板限 1 至 8 个节点。分支或环路按原结构另行绘制。
- 对照 `panel-readback.json` 核实图标和箭头。完整示例见[资产槽位与线性面板](references/domain-rules.md)。

## 4. 生成并核对

确认工作副本保存在 `/app/work/series-spec.json`，不要用初始模板覆盖已有修订。

```bash
python3 -B "$S" build --spec /app/work/series-spec.json --case /input/case.json --input /input --work /app/work --output /app/output
python3 -B /app/output/verify_series_style.py /app/output --input-dir /input
```

检查 `validation.json`、`result.json` 和工作目录的 `delivery-gaps.json`。命令结束后仍可能存在待核项。验收会核对已登记的输入摘要。

1. 对照 `series-manifest.json` 核对 `generated_figures` 和 `declared_figures`。只复用本轮已确认适用、明确登记的成图。换色后不再适用的图必须重绘。
2. `required_files` 同时支持字符串与包含 `path` 的对象。检查目录内未登记文件。必要时用新输出目录重建，保留原文件。
3. 用 `panel-audit.csv`、`label-changes.csv`、`assets-mapping.json` 和联系图核对素材、术语与系列一致性。按原尺寸检查每一幅成图。

能定位的缺件或失效引用只定向修正一轮。交付时说明已完成的图、可复用配置、文件位置和剩余问题。
