# SUBMISSION — 循证学术汇报内容组织引擎（`academic-presentation-architect` v2.0.0）

## 1. 好任务

学术汇报的核心不是“把论文摘抄进 PPT”，而是针对指定**报告目标、听众背景、时长、页数与真实母版/起始稿**完成有据可查的内容取舍、叙事排序、可编辑页面构建与问答预演。基础 Agent 的六大高频失分点：
1. **目录式空洞标题与密集大段文字**（把 `"Results"` 与摘要整段搬上页）；
2. **忽视母版尺寸与起始稿结构**（16:9 硬编码坐标在 4:3 模板溢出、竖图按宽拉伸冲出底边、改编旧稿叠字或残留多余尾页）；
3. **讲稿缺失或机械复读页面要点**；
4. **页内数字漂移、证据无定位、弱证据强结论**（`tentative` 配 `proves/确凿证明`）；
5. **取舍过程黑箱**（删掉/挪入备用页的内容无记录）且缺乏追问预案；
6. **无渲染与几何自检**（形状越界、文本框重叠上线前未发现）。

## 2. 好作品

- **纯 Python 3.9+ 标准库底座 + 可选 `python-pptx`/LibreOffice**（[scripts/deck_engine.py](scripts/deck_engine.py) + [scripts/core_guardrails.py](scripts/core_guardrails.py)）：
  - **OOXML 深度体检（`init`）**：解析 `.pptx`/`.potx` 精确尺寸、母版、全部 `slideLayout`、现有每页字数/图形数、备注与字体，同步递归索引嵌套 JSON、JATS XML `<p>/<table-wrap>`、MD/TXT/CSV/PDF 及图片像素宽高与 SHA-256；
  - **动态尺寸 + 无重叠改编（`build`）**：所有布局按实际 `slide_width × slide_height` 缩放（4:3 / 16:9 / 自定义均零越界）；插图按真实像素宽高比自适应居中；`adapt_existing` 支持 `preserve_existing` 原样保留、非标题旧文本框清理防叠字与多余尾页裁除（自动写入 `change_log`）；原生支持可编辑 **PPTX 表格**、**2–3 栏对比**与 **KPI 指标卡**；
  - **12 项确定性审计（A1–A12）**：页数匹配、时长 `±12%`、唯一行动标题、受众词密度、**中英双语 Bigram-Jaccard 讲稿防复读**、图片存在性、5 级无损证据对齐（含跨段 `suggested_location`）、Q&A 覆盖、`A9` 页内小数/百分比字面保真、`A10` `tentative` 过强论断拦截、`A11` 通用目录词标题拦截、`A12` 导出后 OOXML 形状越界与重叠检测（同时覆盖 `existing_pptx_passthrough` 定制稿！）；
  - **完整可复核交付**：`<stem>.pptx`、LibreOffice 渲染 `<stem>.pdf` + `slide_previews/*.png`（缺工具诚实记 `runtime_blocked`）、离线 `<stem>-preview.html`、**`content-selection-matrix.csv`**、`slide-evidence-map.csv`、`speaker-notes.md`、`qa-prep.md`、`deck-audit-report.md`、`validation.json` 与 `result.json`。
- **2 命令极简闭环**：`init` → `build`（默认非阻断 `rc=0`，严格门禁加 `--strict`），8–14 步交付。

## 3. 好效果

离线同输入消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（全合成样例，非正式评测案例）实跑 **7/7 PASS**：

| 消融项 | 模拟基础 Agent 典型缺陷 | 加载本 Skill 引擎实测结果 |
|---|---|---|
| `A1_slide_count_and_pacing` | 页数不符硬约束、时长严重超时 | 精准捕获 `main_slides != target` 与 `duration` 偏离 `> 12%` |
| `A2_bilingual_bigram_jaccard_notes` | 讲稿复制粘贴页面要点（或中文单字误判） | CJK Bigram-Jaccard 准确区分复读（`>0.72` 拦截）与口语改写（放行） |
| `A3_generic_title_and_overclaim` | 写 `"Results"/"实验结果"` 且弱证据用 `"proves"` | `A11` 拦截目录词、`A10` 拦截 `tentative` 过强论断 |
| `A4_slide_numeric_fidelity_and_grounding` | 页内篡改数字 `92.5%`、写错段落 ID | `A9` 捕获未见于绑定源文本的数字，`A7` 跨段提示 `suggested_location` |
| `A5_ooxml_bounds_and_overlap_detector` | 4:3/16:9 模板文本框越界或重叠 | 纯标准库 XML 检测 `oob_issues` 与 `overlap_issues`（`IoA > 25%`） |
| `A6_selection_matrix_and_qa_export` | 取舍过程不可追溯、无 Q&A 备答 | 导出 `content-selection-matrix.csv`、`qa-prep.md` 与 16:9 HTML 预览 |
| `A7_strict_contract_and_checkpoint_clear` | 漏合同字段或残留早期草稿检查点 | `additionalProperties: false` 合规通过并清除 `.checkpoint_sha` |

配套 [tests/test_workflow.py](tests/test_workflow.py) 提供 **8 项离线回归单测**（涵盖 4:3 动态缩放、竖图等比防溢出、起始稿改编去重裁尾页、表格/KPI/双栏原生构建及 [examples/minimal-demo/](examples/minimal-demo/README.md) 实跑）。
