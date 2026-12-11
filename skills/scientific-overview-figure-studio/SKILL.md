---
name: scientific-overview-figure-studio
description: "Source-bound scientific figure creation and editing studio for scientific_overview drawing workorders, primary biological sources (figure03), and real data charts — emitting editable SVG, vector PDF, and 300-DPI PNG plus source-preserving svg_edit, Okabe-Ito palettes, and numeric/polarity guardrails without claiming export checks replace scientific judgement."
---

# Scientific Overview Figure Creation & Editing Studio (`scientific-overview-figure-studio` v1.0.1)

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 语义抽取与图稿建模 → `build` → 视觉复看 PNG）**，控制在 **8–14 步**内完成交付；stdout 仅输出 25–40 行摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/schematic_engine.py` 的分层 SVG 生成与保图层编辑仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True` 兼容只读 `/skills/weekly-skill`）；自动级联 `cairosvg` / `rsvg-convert` / `inkscape` / `resvg` / `pymupdf` 导出矢量 PDF 与 300-DPI PNG，并支持可选 Matplotlib 源数据图表（`svg.fonttype='none'` 保持文字可选）。完整图形语法与期刊规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：一键盘点材料、已有 SVG 与渲染后端（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/schematic_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

非默认路径材料可重复传 `--material /input/<file>`。该命令自动完成：
1. **三类模式智能识别**：扫描 `/input/`（最深 4 层）文本/MD/JSON/JATS XML/PDF/DOCX、已有 `.svg` 与 CSV/TSV 数据表，给出 `mode_hint`（`schematic` 新建关系示意图 / `svg_edit` 已有 SVG 无损编辑 / `chart` 源数据图表；同一案例可在 `figures[]` 中混合多图/多子图）。
2. **已有 SVG 结构体检**：输出 `/app/work/svg-inventory.json`，列出 `viewBox`、图层 `<g id>`、可选 `<text>` 文本、字体、十六进制配色及红绿冲突预警。
3. **渲染后端探针与早期检查点**：探测可用 PDF/PNG 导出后端，输出 `/app/work/case-brief.md`、`/app/work/material-index.json`、预填 `/app/work/schematic-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：科学实体-关系建模或无损编辑指令编写

精读 `/input/` 实际科研材料（**若存在生物原文献或数据表，严格以原文为事实真源**），基于 `/app/work/schematic-spec.starter.json`（样例见 [assets/schematic-spec-template.json](./assets/schematic-spec-template.json)）编写 `/app/work/schematic-spec.json` 与说明 `/app/work/answer.md`。

### 六条科学绘图保真红线（直接决定 40 分实际效果与 25 分增益）

1. **严禁极性反转与方向颠倒（最高优先级）**：区分 7 类语义连接——`activate`/`promote`/`induce`（实线实心三角 `->`）、`inhibit`/`repress`/`suppress`/`block`（橙红实线垂直 **T 型钝端** `-|`）、`catalyze`/`mediate`（点划线空心菱形）、`bind`/`interact`（双圆端）、`transform`/`flow`/`sequence`（流程箭头）、`bidirectional`（双箭头）、`indirect`/`uncertain`（虚线空心 V 箭头 + `?`）。**绝不把抑制画成激活、把包含画成并列、把推测画成已证实。**
2. **零幻觉实体与逐元素原文溯源**：图中每个节点（基因、蛋白、化合物、步骤、模块、浓度、时间点、单位）与每条边都必须填写 `source_ref: {source_id, location, quote}`，严禁添加材料中不存在的基因名、剂量或时间点。多源描述矛盾时，用 `uncertain` 虚线或脚注显式标注并记入 `uncertainties.human_confirmation_needed`。
3. **层级布局与复杂图直通（`passthrough_svg`）**：
   - 有细胞区室/模块用 `compartments[]` + `layout: "compartment_grid"`，链式机制用 `row_flow`/`top_down`；斜体基因/物种入 `italic_terms[]`，关键实体入 `scientific_entities[]` 做逐字拼写核查。
   - 若需自由绘制生物膜/细胞器或复杂多面板组合图（如 `figure03`），可先用 Python 脚本生成含真实 `<text>` 的分层 SVG 至 `/app/work/<name>.svg`（Matplotlib 设 `svg.fonttype='none'`、`pdf.fonttype=42`），再经 `mode: "passthrough_svg", source_svg: "/app/work/<name>.svg"` 过 `build` 统一完成 `300-DPI` PNG（写入 `pHYs`）+ PDF 导出与全量审计；`basename` 优先对齐题面指定文件名。
4. **图例与配色强制同步**：默认 `show_legend: true`，`<g id="layer-legend">` 直接由图中实际绘制的节点 `category` 与边 `relation` 确定性生成，保证图例与图面 **100% 一一对应**；默认采用色盲友好的 **Okabe-Ito** 出版配色，避免原始纯红+纯绿冲突。
5. **已有 SVG 必须保图层无损编辑**：遇到修改任务（`mode: "svg_edit"`），指定 `source_svg` 与精准 `operations[]`（`replace_text` / `replace_color` / `set_stroke_width` / `set_font_family` / `italicize_terms` / `move_element` / `scale_rect_bar` / `set_attr` / `add_text_annotation` / `delete_element`），**严禁整张重画丢弃原有图层与 ID**；引擎自动注册标准 SVG 命名空间（零 `ns0:` 污染）并输出修改前后元素保留差分。
6. **必须真实视觉复看渲染 PNG**：`build` 完成后，**务必打开 `/app/output/*.png` 检查**文字换行、箭头/T 型端朝向、边标签避让、分区对齐与图例完整性；发现拥挤或遮挡时调大 `gap_x`/`gap_y`、切 `compartment_orientation` 或指定 `tier` 后重跑 `build` 一次。

---

## 第三步：一键出图、PDF/PNG 导出与 10 项合规审计（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/schematic_engine.py" build \
  --spec /app/work/schematic-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，异常写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动完成：
- **分层可编辑 SVG**（`layer-background/title/compartments/edges/nodes/edge-labels/legend/footer`，全内联几何箭头防 MuPDF/Office 丢 `<marker>`，真实可选 `<text>`）+ **矢量 PDF + 300-DPI PNG**；
- **10 项审计**：5 级原文短引溯源、**激活↔抑制极性反转拦截**、数值单位漂移拦截、图例同步、AABB 节点/边标签重叠与画布裁切检测、字体/线宽期刊下限、红绿配色预警、PNG 非空白墨水率校验、SVG 无损保留差分、`output_contract` 严格校验并清除 `.checkpoint_sha`；
- **完整交付物（`/app/output/`）**：`<basename>.svg`、`<basename>.pdf`、`<basename>.png`、`entity-relation-provenance.csv`、`export-audit.json`、`schematic-spec.snapshot.json`、`reproduce.py`（改数据即可一键重绘）、`schematic-report.md`、`validation.json`、`result.json`。

---

## 异常处理原则

- **来源缺失 / 关系模糊 / 数值矛盾**：严禁补造实体或方向；将不确定连接标为 `relation: "uncertain"`（虚线 `?`），在 `footer_note` 与 `uncertainties` 写明缺口，按实际完成度诚实标 `partial` 或 `insufficient_evidence`。
- **缺少外部 SVG 渲染器**：若沙箱无 `cairosvg`/`rsvg-convert`/`inkscape`/`resvg`/`pymupdf`，仍完整输出合规可编辑 `.svg`、`reproduce.py` 与溯源表，并将未生成 PDF/PNG 如实记入 `uncertainties.runtime_blocked`，绝不伪造占位图。
- **SVG 编辑操作 0 命中**：检查 `validation.json` 的 `zero_hit_ops` 与 `/app/work/svg-inventory.json` 实际文本/ID/颜色，修正 `operations` 后重跑。

> **Organizer Scope Guard (challenge-38e0cc33)**: Ground `figure03` in primary biological sources and charts in actual source data; real editable SVG/PNG/PDF and source-preserving SVG edits required.
