# G01 系列图素材复用与风格统一 — 领域规则与生图风格锁模板

## 1. SVG 统一与安全护栏细则
1. **色值与样式归一**：`harmonize()` 自动将 3 位短色值（`#f00`）与 `rgb(255,0,0)` 归一为 6 位小写十六进制后匹配 `color_remapping`，仅修改属性和行内样式，保留原生可编辑 `<text>` 与路径结构。
2. **素材绑定隔离**：`bind()` 仅替换明确声明的 `rect`/`image` 图标槽位（若旧图标为复合 `<g>` 占位组，须核对边界后显式传入 `allow_group_replace: true` 与 `slot_box: [x, y, w, h]`）；自动为被绑定图标添加唯一 ID 前缀并更新内部 `url(#...)`/`href="#..."` 引用，保留父级变换并记录原素材 SHA-256。
3. **科学符号与数值不变量**：`panel_check()` 强制核查每条 `<text>` 节点中的数值、科学记数法、比较符（`<=`/`>=`/`≤`/`≥`/`±`）、反应箭头（`→`/`⇌`）、上下标及独立轴单位（区分 `mg` 与 `Mg`、`mW` 与 `MW`），并校验 `protected_by_file` 中的整词短语完整存在。
4. 带箭头、遮罩、样式表或渐变的 SVG 优先使用 resvg-py，其次尝试 rsvg-convert 或 CairoSVG。只剩 PyMuPDF 时逐图核对方向、色彩和裁剪。

## 2. 生图模型系列风格锁定提示词模板（轨道 B）
调用 `environment/resources.yaml` 提供的平台生图模型处理系列图或增补/替换新图时，使用统一锚定模板：

```text
Generate/update Figure <K> in a unified scientific figure series matching the attached Style Reference
and reusing the exact supplied icon assets (<asset_list>).

Locked Series Style Rules (MUST stay 100% consistent across all figures):
- Visual style: <flat vector / clean scientific diagram / line weight / shading>
- Color palette: Primary=<#...>, Secondary=<#...>, Accent=<#...>, Background=<#FFFFFF>
- Typography: <font_family>, crisp readable labels, no overlap or clipping
- Shared object icons: reuse identical shape, color and proportions for <object_A>, <object_B>

Exact Scientific Content to Preserve (DO NOT alter counts, order, directions, numbers, or units):
- Stages/Nodes (exact count & order): <...>
- Arrows & flow directions: <A -> B -> C>
- Exact labels & units: <...>
```

## 3. 位图可选自检配置（`raster_checks`）
对含清晰独立水平/竖直实心直箭头的位图，可在 `series-spec.json` 追加：
```json
{
  "raster_checks": {
    "panel.png": {
      "size": [1536, 1024],
      "regions": [{"name": "module_a", "box": [120, 200, 480, 460], "min_ink": 0.01}],
      "arrows": [{"box": [490, 310, 610, 360], "direction": "right", "threshold": 100}]
    }
  }
}
```
曲线、虚线、双向或低对比箭头请结合 `/app/work/series_contact_sheet.png` 目视核对。

## 栅格参考图与图像工具

工单要求生图、重绘或补绘时，先查看平台资源说明并使用可用的图像生成或编辑工具。一次处理一张目标图。交给工具的是原始参考图、指定素材及当前面板的修改说明，其他面板沿用同一份样式配置。脚本只准备清单、检查和封装文件，不能代替这次调用。

1. 在规格中设置 `reference_raster` 和 `image_requests`。每个请求填写最终文件名、改动、参考图、素材与保护项。下面是字段示例，按本次输入替换。
```json
{"file":"panel-B.png","reference":"panel-A.png","assets":["icons/reader.png"],"brief":"仅将读数器换成指定图标，沿用参照图的配色和线宽。","preserve":["两个节点","左向右的一支箭头","5 mW"]}
```
2. 提示词逐项说明“保留什么、只改什么、哪些对象必须用给定文件、画布和文字如何排”。已有图优先局部编辑。图标要求逐像素一致时直接复用原资产。数字、单位和公式在可精确排版的图层上完成。
3. 把真实成图放进输出目录，文件名加入 `delivered_figures`。纯位图任务设置 `target_svgs` 为空列表。以当前规格运行第 4 节的构建命令。查工作目录 `image-requests.json` 和 `series_contact_sheet.png`。
4. 逐图放大比对内容、对象数、箭头、拼写和边缘。确认后将该图记录中的 SHA-256 写入对应请求的 `review.sha256`，并用 `review.observations` 说明实际看到的对象和方向。成图改变后重新核对。缺图、复制原图、拿 SVG 预览充作新图或未复核时保留 `partial`。
5. 用 `raster_checks` 按成图像素设置 `size`、`regions` 和 `arrows`。孤立直箭头填 `box` 与 `direction`，范围不包含相邻节点。墨量和形状检查不能证明文字或复杂走线准确。

无可用模型时，保留已核验图稿、待补图清单和素材要求，说明未完成的图。交付提示词时写入 `new_panel_brief`，勿将提示词列为图片。

## 资产槽位与线性面板

`target_svgs` 只列要改的主图。图标绑定采用输入目录的相对路径。保留原路径、坐标、视口、组变换、绘制顺序、公式基线和箭头方向。

```json
{"asset_bindings":{"panel.svg":[{"target_id":"slotA","asset":"icons/reader.svg"}]},"protected_by_file":{"panel.svg":["5 mW","37 °C"]}}
```

- 每个槽位只绑定一次。可直接绑定 SVG、静态 PNG 或 JPEG。位图以原始字节等比嵌入，周边文字和连线仍可编辑。逐项核对源摘要、可见图标与方向，勿将位图称为矢量图。复用同一图标时使用不同槽位。确认替换整个组才提供 `allow_group_replace` 与 `slot_box`。核对 `bound_slots` 的源摘要、缩放比例以及渐变和样式的实际效果。
- `style_tokens.font_size_map` 逐项映射字号。`border_radius` 只调整已有圆角的根层矩形。明确要求统一全部根层矩形时设置 `apply_rect_radius` 和 `geometry.rect_border_radius_px`。`fit_text_edges` 仅处理无复杂变换的简单文字，逐项查看 `edge_label_review`。
- 仅当输入明确给出线性图的全部对象、标签、素材与连线时，才把 `panel_plan` 指向该输入 JSON。可填写 `case.json` 读取其中的 `new_panel`。计划包括 `file`、`axis`、有序 `nodes` 和有向 `edges`。每个节点包含 `id`、`label`、`asset`。可选 `canvas` 指定宽高。
- 计划支持横排或竖排 1 至 8 个节点，只连接相邻节点，每对至多一条箭头。无连线必须明确提供空数组。分支图或环路不可猜测顺序，按原结构另行绘制。查工作目录 `panel-readback.json` 复核图标、节点和方向。

## 交付清单与复用图稿

在同一输出目录重新初始化后，先前清单会归档到工作目录，重新构建后才能通过验收。验收命令加 `--input-dir` 可核对已记录的源 SVG、所用图标、面板计划与输入目录内的工单。省略该选项时仅检查交付目录。

`required_files` 可使用 `"a.svg"` 或 `{"path":"a.svg"}`。可选文件加 `"required":false`。路径相对于输出目录。再次构建时，在 `target_svgs` 列出本轮应重绘的每张图。仅在确认图稿仍适用并已复核后，才用 `delivered_figures` 登记要沿用的文件。核对 `series-manifest.json` 的 `generated_figures` 和 `declared_figures`。要求整个目录时须检查 `unclaimed` 一栏，另建空目录复跑即可保留原文件。

检查 `validation.json`、`result.json` 和工作目录的 `delivery-gaps.json`。缺件或失效引用只返修相应图。重新构建后再验收，默认模式退出码为零也可能仍需复核。

1. 逐行查 `panel-audit.csv` 和 `label-changes.csv`，把原图、输出 SVG 与 PNG 对照。带样式表、渐变、箭头或裁剪的图先用 resvg-py、rsvg-convert 或 CairoSVG。只剩 PyMuPDF 时放大确认未丢失箭头、遮罩和颜色。
2. 对照 `unified-style-config.json` 中的 `consistency_audit` 核对字体、色板、残留术语和画布比例。`reference_check` 仅抽查有色前景。灰阶、渐变和量化色标另行审阅。
3. 按交付契约核实文件名、面板数量、`assets-mapping.json` 和 `series-manifest.json` 的文件摘要。联系图用于并排审阅，原尺寸图用于判定细节。只报告已实际完成的处理，单列未解决项。
