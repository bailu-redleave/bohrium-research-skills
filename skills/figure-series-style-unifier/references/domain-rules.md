# G01 系列图素材复用与风格统一 — 领域规则与生图风格锁模板

## 1. SVG 统一与安全护栏细则
1. **色值与样式归一**：`harmonize()` 自动将 3 位短色值（`#f00`）与 `rgb(255,0,0)` 归一为 6 位小写十六进制后匹配 `color_remapping`，仅修改属性和行内样式，保留原生可编辑 `<text>` 与路径结构。
2. **素材绑定隔离**：`bind()` 仅替换明确声明的 `rect`/`image` 图标槽位（若旧图标为复合 `<g>` 占位组，须核对边界后显式传入 `allow_group_replace: true` 与 `slot_box: [x, y, w, h]`）；自动为被绑定图标添加唯一 ID 前缀并更新内部 `url(#...)`/`href="#..."` 引用，保留父级变换并记录原素材 SHA-256。
3. **科学符号与数值不变量**：`panel_check()` 强制核查每条 `<text>` 节点中的数值、科学记数法、比较符（`<=`/`>=`/`≤`/`≥`/`±`）、反应箭头（`→`/`⇌`）、上下标及独立轴单位（区分 `mg` 与 `Mg`、`mW` 与 `MW`），并校验 `protected_by_file` 中的整词短语完整存在。
4. **带箭头 `<marker>` SVG 渲染**：当 SVG 含 `<marker>`/`<pattern>`/`<mask>` 且容器安装了 `rsvg-convert` 时优先使用以防丢箭头，否则自动回退至 `cairosvg` / `pymupdf`。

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
