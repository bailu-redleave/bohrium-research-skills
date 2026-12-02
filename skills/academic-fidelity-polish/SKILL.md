---
name: academic-fidelity-polish
description: 对用户提供的中英文期刊论文、学位论文、基金申请书、审稿回复、英文摘要或双语科研稿件进行保真学术语言润色、语法句法修正、中式英语/直译腔改写、跨章节术语与缩写一致性治理及目标文体适配，并交付完整改稿、逐句修改日志、可视化修改对照报告与确定性事实守恒核验。适用于明确要求润色、校订、语法修正、学术化表达、术语统一、去直译腔或保持原意的双语学术改写；纯内容问答、概念解释、文献检索、科研方法设计、观点扩写或仅评审稿件而不改稿时严禁触发改写流程。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib"
---

# 学术语言保真润色（Academic Fidelity Polish v2.0）

## 1. 触发闸门与核心标准

**何时触发**：用户明确要求对学术文本进行语言润色、语法句法修正、学术语气与期刊风格调整、术语表统一、缩写治理、中式英语/直译腔改写或受控双语润色。

**何时不触发（严禁越权改稿）**：仅询问某词是否地道、解释语法规则、检索文献、评估研究创新性、设计实验方案或请求“只提修改建议不要改正文”时，**直接回答问题，不生成改稿文件**。

本技能围绕四个可核验标准执行：

1. **改得对**：真正消除语法、句法、搭配、标点、拼写及中式直译硬错误，而不是用模糊换词掩盖错误；
2. **说得像**：贴合目标体裁（期刊论文 / 学位论文 / 基金申请书 / 审稿回复 / 英文摘要）与受众语域，全篇术语、拼写变体、连字符与缩写首现统一；
3. **没改坏**：严守四级论断强度、因果与关联区别、否定与限定范围、数字/有效数字/复合单位/显式比较符、化学与生物索引标识、引用（含编号/LaTeX/Bohr/作者-年份）、图表公式指向及阴性结果与局限性；
4. **讲得清**：主产物必须同时交付**完整可编辑改稿**、**100% 覆盖的逐句修改日志（`change-log.jsonl`）**、**人类可直读的修改对照报告（`change-report.md`）**与**实跑保真审计报告（`fidelity-audit.json`）**，每处改动均有原文、改文、修改类别与可核验具体理由。

## 2. 事实与需求优先级

按以下优先级裁决，冲突不得静默消解：

1. 当前任务说明、受众、目标体裁、指定范围及 `/input/case.json` 中的 `output_contract`；
2. 原稿、事实底稿、用户术语表与目标期刊/机构风格指南；
3. 本技能的最小编辑与事实守恒规则；
4. 无冲突时适用的通用学术文体惯例。

在评测环境中，先读取实际存在的 `/input/case.json`、`/input/task.md` 及全部材料文件，记录准确的 `case_id` 与 `output_contract` 声明字段。工作中间文件写入 `/app/work`，最终交付物写入 `/app/output`。长稿应尽早写出可验证的阶段性产物，再完成全量精修。

## 3. 不可破坏的信息底线

润色与翻译改写前后必须逐句守恒：

- **四级论断强度**：Tier 4（`prove`/`establish`/`confirm`/`demonstrate`｜证明/证实）≠ Tier 3（`show`/`indicate`/`reveal`｜表明/显示）≠ Tier 2（`suggest`/`imply`/`preliminarily`｜提示/初步表明）≠ Tier 1（`may`/`might`/`could`/`potentially`/`likely`｜可能/有望/推测）。不得跨级升格或降格，也不得删除限定词。
- **因果与关联**：`associate`/`correlate`/`predict`（相关/关联）不得改为 `cause`/`drive`/`induce`/`lead to`（导致/引起/介导）。
- **否定与条件范围**：`not`/`no`/`without`/`fail to`/`only`/`in vitro`/`under the tested conditions`（未/无/并非/仅/在本研究条件下）的否定与限定范围不得丢失、扩大或跨句错位。
- **数值、复合单位与显式比较符**：所有数字、有效数字（如 `1.50` 不得改为 `1.5`）、正负号、上下界与端点（`≤ 8 ms` 不得变为 `> 8 ms` 或丢失 `<`）、样本量、统计量及复合单位（`mg/kg`、`kJ·mol⁻¹`）严禁改动或顺手换算；纯连字符范围（`10-20` → `10–20`）可在风格需要时规范为短破折号。
- **化学/生物索引标识与公式代码**：`CO2`/`PM2.5`/`IL-6`/`p53`/`SARS-CoV-2` 等索引数字、行内/独立公式、LaTeX 命令、代码块、URL/DOI、Bohr 标记（`[[cite:...]]`/`[[ref:...]]`/`[[img:...]]`）逐字保护。
- **引用与交叉指向**：编号引用 `[1–3]`、LaTeX `\cite[...]{...}`（含前后注记）、Bohr 引用键、作者-年份引文 `(Smith et al., 2020)` 及图表公式面板编号（`Fig. 2a`/`Supplementary Fig. S1`/`Table 2`/`图 1`）不得错号、漏号或编造来源。
- **不利结果与原文缺口**：阴性结果、异常值、研究局限必须保留；原稿中的占位符（`TBD`/`待补充`）、缺失附件或跨节数据矛盾不得自行补造，须显式标入不确定性清单。

## 4. 四步标准执行流水线

所有脚本均位于当前加载技能目录 `<skill-dir>/scripts/`，使用 Python 3.9+ 标准库、零网络、零外部依赖，禁止依赖当前工作目录。

### 步骤 1：无损切分、事实底账与全篇预检雷达

对原稿（支持 `.md`、`.txt`、`.tex`、`.docx` 及多章节文件列表）运行预检脚本：

```bash
python3 "<skill-dir>/scripts/prepare_manuscript.py" \
  --input "/input/<manuscript>" \
  --out-dir "/app/work" \
  --style auto
```

按任务补充参数：有用户术语表加 `--termbase "/app/work/termbase.json"`；目标体裁明确时将 `--style` 设为 `journal_en`、`journal_zh`、`abstract_en`、`grant_zh`、`grant_en`、`rebuttal`、`thesis_zh` 或 `thesis_en`（规则见 `assets/style-profiles.json`）；仅润色指定章节加 `--sections "Abstract,Introduction"`。

脚本输出：
- `/app/work/source.txt`：严格 UTF-8 只读原文快照；
- `/app/work/units.jsonl`：100% 无损偏移切分的逐句/结构单元（含 `protected` 标记、每句事实底账 `facts` 及预检问题 `flags`）；
- `/app/work/diagnostics.json`：全篇预检雷达（编码健康、中英日混排识别、英美拼写混用、连字符漂移、图表格式混用、缩写全生命周期问题、口语/宣传词/中式英语命中、原稿占位符与悬空引用）；
- `/app/work/termbase-candidates.json`：自动提取的缩写与变体候选（**仅作核对起点，严禁凭首字母猜测未知全称**）。

先读 `/app/work/diagnostics.json`，与用户术语表、风格指南合并确定本次润色的术语锁定表 `/app/work/termbase.json`（格式见 [contracts.md](references/contracts.md)）和风格记录（参考 [style-profile.md](references/style-profile.md)）。若术语表存在内部冲突，先记录冲突并仅处理无冲突项。

### 步骤 2：双通道分步最小编辑（生成紧凑补丁）

按 [editing-rules.md](references/editing-rules.md) 对 `in_scope: true` 且 `protected: false` 的单元执行**双通道润色**：

- **通道 A（四步最小编辑）**：依次修正 **(1) 硬错误**（主谓一致、时态语态、冠词介词、单复数、搭配、标点）→ **(2) 术语与缩写**（规范词统一、大小写与连字符、首次出现定义）→ **(3) 文体与中英表达**（贴合目标体裁、去口语/宣传化、重构直译腔与冗余名词化）→ **(4) 可读性**（仅在确实影响理解时拆长句或消歧义）。原句无问题则保持原样，不为了“改写率”做同义词替换。
- **通道 B（独立对抗回读 / 关键从句回译）**：逐条仅从“证伪语义等价”视角复核：论断强度是否漂移？否定/限定范围是否改变？因果与关联是否混淆？主语重构是否无依据引入 `we`？中译英或双语改写时，对含情态词、否定词、比较级和条件从句的句子做回译核对。

将**仅发生修改或需标注 `uncertainty` 的单元**写入紧凑补丁 `/app/work/edits-patch.jsonl`（每行一个 JSON 对象），然后一键无损合并为 100% 覆盖的 `change-log.jsonl` 和完整改稿：

```bash
python3 "<skill-dir>/scripts/apply_edits.py" \
  --source "/app/work/source.txt" \
  --units "/app/work/units.jsonl" \
  --patches "/app/work/edits-patch.jsonl" \
  --edits-out "/app/output/change-log.jsonl" \
  --target-out "/app/output/polished.md" \
  --overwrite
```

- 补丁只需包含 `id`、`polished`、`categories`、`reason`、`uncertainty`（可选 `terms`、`sources`、`back_translation`、`uncertainty_type`、`merge_with`）；
- 未出现在补丁中的单元自动保留原稿精确文本并写入 `action: "keep"`、`categories: ["none"]`，从机制上杜绝复制漏字与覆盖缺口；
- 若需合并相邻两句，在首句补丁中使用 `"merge_with": ["S005"]` 并在 `reason` 中说明；拆分长句直接写在原单元 `polished` 中。
- 简短片段也可直接手写完整 `change-log.jsonl` 并通过 `fidelity_audit.py --assemble` 组装。

### 步骤 3：确定性保真审计与可视化修改报告渲染

运行全量审计并同步生成人类可直读的逐句对照报告：

```bash
python3 "<skill-dir>/scripts/fidelity_audit.py" \
  --source "/app/work/source.txt" \
  --target "/app/output/polished.md" \
  --edits "/app/output/change-log.jsonl" \
  --report "/app/output/fidelity-audit.json" \
  --render-report "/app/output/change-report.md" \
  --require-full-coverage \
  --strict-warnings
```

按任务补充参数：
- 有术语表加 `--termbase "/app/work/termbase.json"`；
- 明确体裁时加 `--style <profile>`；
- 期刊要求摘要与正文分别定义缩写时加 `--section-abbreviation-check`；
- 中译英/英译中或跨语种润色对照时加 `--mode translate` 或 `--mode bilingual`（启用跨语种单位映射、`图 1`↔`Fig. 1` 规范指向对齐、双语术语对齐与统一四级论断强度守恒检查）。

退出码 `0` 表示确定性检查通过，`1` 表示存在需修正差异或未消解警示，`2` 表示输入或格式错误。逐条按报告中的单元 ID 修复问题并重跑，**绝不通过删规则或伪造报告制造通过**。即使退出码为 `0`，仍须对复杂指代、中文数词、跨句逻辑做最终人工式通读确认。

### 步骤 4：组装平台结果并校验 `output_contract`

根据 `/input/case.json` 的真实合同写出 `/app/output/result.json`，保留准确的 `case_id` 与全部声明字段（含可选字段），然后复跑合同核验：

```bash
python3 "<skill-dir>/scripts/fidelity_audit.py" \
  --source "/app/work/source.txt" \
  --target "/app/output/polished.md" \
  --edits "/app/output/change-log.jsonl" \
  --report "/app/output/fidelity-audit.json" \
  --render-report "/app/output/change-report.md" \
  --case "/input/case.json" \
  --result "/app/output/result.json" \
  --require-full-coverage \
  --strict-warnings
```

若任务额外要求可编辑 `.docx`/`.pptx` 或可视化预览，须生成真实可打开文件并校验路径存在；工具缺失时如实保留可编辑 Markdown/JSONL 成果并在不确定性中标明 `execution_error`。

## 5. 三类异常与不确定性显式分流

在 `change-log.jsonl`、`change-report.md` 与 `result.json` 中严格区分三类边界，不合并成笼统错误（合同另有枚举时沿用合同枚举并在说明中保留差异）：

- **`material_missing`（材料缺失）**：缺少指定章节、术语表、参考表或原稿含 `TBD`/`待补充`、悬空引文；
- **`needs_human_review`（无法判断/需人工确认）**：术语表内部冲突、未知缩写全称、目标文体不明、原稿跨章节数值矛盾、中英日混排中非目标语种片段或需作者拍板的论断措辞；
- **`execution_error`（运行失败）**：UTF-8 严格解码失败、损坏压缩包/DOCX、脚本参数错误或外部转换工具不可用。

完整异常处理策略见 [edge-cases.md](references/edge-cases.md)。

## 6. 参考文档与可复用资产索引

- 文体矩阵、四级论断阶梯与去直译腔改写规则：[references/editing-rules.md](references/editing-rules.md)
- JSONL / 术语表 / 审计报告 / 平台合同数据结构：[references/contracts.md](references/contracts.md)
- 全部异常场景与长稿/重复运行处置手册：[references/edge-cases.md](references/edge-cases.md)
- 跨章节风格记录模板：[references/style-profile.md](references/style-profile.md)
- 盲评对照与创新边界方法：[references/self-evaluation.md](references/self-evaluation.md)
- 风格配置与术语/评分模板：`assets/style-profiles.json`、`assets/termbase-template.json`、`assets/termbase-example-biomed.json`、`assets/scorecard-template.json`
- 合成示意样例（非正式评测案例）：`examples/`

## 7. 最小调用示例（虚构合成样例）

> 以下仅为接口与流程示意，非正式评测案例或其答案。

**输入原文**（英文摘要单句）：
> `The results suggests that the machine-learning model significantly reduce latency (≤ 8 ms) in 8 of 10 trials, which may indicates a potential benefit [4].`

**术语表**：`canonical: "machine learning model"`, `aliases: ["machine-learning model"]`

**紧凑补丁 `edits-patch.jsonl`**：
```json
{"id":"S001","polished":"The results suggest that the machine learning model significantly reduces latency (≤ 8 ms) in 8 of 10 trials, which may indicate a potential benefit [4].","categories":["grammar","terminology"],"reason":"修正三处动词形式（results suggest、model reduces、may indicate），并依术语表将 machine-learning model 统一为 machine learning model；保留 may、potential、≤ 8 ms、8 of 10 与 [4]。","uncertainty":""}
```

**执行命令**：依次运行 `prepare_manuscript.py` → `apply_edits.py` → `fidelity_audit.py --termbase ... --render-report ... --require-full-coverage --strict-warnings`，得到 `polished.md`、`change-log.jsonl`、`change-report.md` 与 `fidelity-audit.json`（退出码 `0`）。更多端到端合成样例见 `examples/README.md`。
