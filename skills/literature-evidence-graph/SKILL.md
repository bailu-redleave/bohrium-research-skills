---
name: literature-evidence-graph
description: 从两篇或多篇科研论文的 JSON 材料（含 JATS 段落 ID）构建可回查的证据知识图谱，执行科研实体与关系抽取、跨篇别名对齐、同名冲突处理、来源绑定、增量合并、图谱导出及至少三个真实查询时使用；也用于核验已有图谱的段落证据与跨篇合并。不适用于仅需单篇摘要、普通翻译、文献计量可视化、纯 XML 转换或无需可回查图谱的一般问答。
---

# 文献证据知识图谱

## 快速开始

用一条命令登记材料、索引段落并保留阶段结果：

```sh
SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
python3 "$SKILL_ROOT/scripts/bootstrap_case.py" --case /input/case.json --input /input --work /app/work --output /app/output
```

查 `bootstrap-summary.json` 中的 DOI、来源 ID、各来源段落数和索引错误。先按来源分别抽取和核验 JATS 段落引文，再比较跨篇候选对齐。对同名对象尤其要核对对象身份与实验条件。最终执行任务要求的实际查询，记录返回证据，并验证导出的图谱和预览。

查询“这个方法沿哪些 `uses` 关系连接到目标”时，使用 `type=path`、`predicate=uses`，并按问题指定 `directed` 和 `source_id`。核对沿途每条边的引文。保留空结果及检索范围，避免将其他关系误写为该方法的证据。

若论文材料采用自定义文件名，可向上述命令重复传入 `--material /input/paper-a.json` 和 `--material /input/paper-b.json`。显式列表应包含本次需要索引的全部论文。

## 目标与边界

把实际提供的论文转换为可查询、可导出、可逐条回查的图谱。每个实质节点和边必须有独立论文的 `source_id`、组织方 JATS `paragraph_id` 及连续原文短引。不得用常识补充实体，不得把共现写成因果或优劣势，不得把根级第一篇论文的 DOI、题名、作者赋给第二篇。

本技能聚焦跨篇实体对齐、证据绑定、增量更新和查询。若用户只需摘要或翻译，不启动本流程；若原始任务另有限制，原任务优先。

## 资源与依赖

将 `$SKILL_ROOT` 设为当前已加载技能目录；评测安装位置通常为 `/skills/weekly-skill`，不得把进程工作目录当作技能目录。

- `assets/graph-schema.json`：图谱交换格式。
- `references/method.md`：实体、关系、证据和对齐判定规则。
- `references/usage.md`：完整命令及明确标注的合成示例。
- `scripts/material_index.py`：提取并索引真实段落。
- `scripts/suggest_alignments.py`：仅生成候选，不自动合并。
- `scripts/merge_graphs.py`：按人工审读后的决定执行增量合并。
- `scripts/validate_graph.py`：校验结构、短引、来源、对齐，并重放查询以排除篡改或过期结果。
- `scripts/validate_result.py`：按原 `output_contract` 校验最终结果、嵌入内容、状态和产物。
- `scripts/query_graph.py`：实际执行查询并附完整证据。
- `scripts/export_graph.py` 导出 GraphML、Markdown、SVG。PNG 优先从同一 SVG 渲染，支持 PyMuPDF，在可用时以 Matplotlib 作为备选。

核心脚本仅需 Python 3.9 及以上的标准库。PNG 使用环境预装的可选渲染后端。版本 v1.1.0 保留原图谱 schema 1.0。

## 执行流程

### 1. 读取契约并建立检查点

完整读取 `/input/case.json`、`/input/task.md` 及实际材料清单。先确认 `case_id`、研究主题、两篇论文的真实身份、用户指定问题和 `output_contract` 的全部字段、类型、枚举及必填项。不得根据文件名猜测科学内容。

创建 `/app/work` 与 `/app/output`。按原契约先写一份诚实的 `/app/output/result.json` 检查点：已取得的字段填实际值，未完成字段用契约允许的空数组、空对象或 `null`，状态为 `partial`，并记录待处理事项。此后每完成一个阶段即更新，避免超时只留下说明而没有结果。

### 2. 建立来源登记与段落索引

```bash
python "$SKILL_ROOT/scripts/material_index.py" \
  --input /input --output /app/work/material-index.json
```

读取输出的 `sources`、`warnings`、`errors`，再对照 `corpus-manifest.json`、`primary-material.json`、`secondary-material.json` 和汇总 `material.json`。同一论文的不同序列化格式只算一个来源；只有不同论文的独立 `source_id` 才能提供跨篇证据。根级 `DOI/title/authors` 仅属于第一篇。

登记表里的 DOI 与 `source_id` 应一一对应。若材料内的 DOI 与既有登记冲突，先从原始元数据核实论文身份，再重建索引和受影响的证据边。索引会拒绝将冲突材料的段落挂到已登记的其他论文上。

若脚本报错，读取实际 JSON 结构并修复提取或按显式 `--material` 重跑；不得编造 `source_id` 或段落。位置是 JATS 段落 ID，不是 PDF 页码。本任务包没有 PDF 页码时，结果中不得出现“原 PDF 第 1 页”之类定位。`secondary-publisher.xml` 仅用于核对线性化公式、上下标和原文，不推断未提供的图像、附件或底层实验数据。

### 3. 分篇抽取，暂不跨篇合并

完整阅读两篇正文，分别建立 `/app/work/primary-graph.json` 与 `/app/work/secondary-graph.json`，遵循 `assets/graph-schema.json` 和 `references/method.md`。首篇节点、边使用稳定前缀（如 `p-n001`、`p-e001`），第二篇使用另一前缀（如 `s-n001`、`s-e001`）。

- 保留任务要求的 Researcher、Material、Method、Task、Metric、Result 等实体；不必为了凑类型制造节点。
- `scope=concept` 仅用于通用概念；具体样品、数据集、模型实例、实验条件和数值结果使用 `study_instance`。
- 每条边记录方向、谓词、条件、`claim_type` 和证据强度。条件未说明时明确写“所供正文未报告”，不留空，也不写成无条件成立。
- 短引必须是相应段落中连续、逐字可定位的片段；仅统一空白。不要用省略号拼接两个位置。
- 数值、单位、样本和条件保持在来源所属节点、属性或边上；不跨篇求平均，不合成一个结论。

分别运行校验；分篇阶段使用 `--allow-incomplete-corpus`，因为另一篇尚未并入：

```bash
python "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/work/primary-graph.json --index /app/work/material-index.json \
  --case-id "$CASE_ID" --allow-incomplete-corpus \
  --output /app/work/primary-validation.json
python "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/work/secondary-graph.json --index /app/work/material-index.json \
  --case-id "$CASE_ID" --allow-incomplete-corpus \
  --output /app/work/secondary-validation.json
```

先修复所有错误，再进行跨篇对齐。警告必须逐条审读；若确实可接受，在结果的不确定性或方法说明中记录理由。

### 4. 审读候选并执行增量合并

```bash
python "$SKILL_ROOT/scripts/suggest_alignments.py" \
  --primary /app/work/primary-graph.json --secondary /app/work/secondary-graph.json \
  --output /app/work/alignment-candidates.json
```

候选只用于减少比对工作。打开每个候选的两段原文，并补充脚本未发现的缩写或全称候选。将每个审读过的候选标为 `merged`、`kept_distinct` 或 `candidate_unresolved`，在 `/app/work/alignment-decisions.json` 中给出两篇证据及理由。一个第二篇节点可对应多个首篇候选，每个候选都须有独立决定，但最多只能有一个 `merged` 目标；其余候选保持不同或未决，不得省略。

仅名称、缩写、通用方法或材料术语相同，不能证明物理样品、模型实例、数据集、实验条件相同。不同对象必须 `kept_distinct`；证据不足必须 `candidate_unresolved`。只有明确的概念同一性或实例身份证据才可合并。数值或结论不同不一定互相矛盾，也可能是条件不同；保留双方并准确分类。

```bash
python "$SKILL_ROOT/scripts/merge_graphs.py" \
  --primary /app/work/primary-graph.json --secondary /app/work/secondary-graph.json \
  --decisions /app/work/alignment-decisions.json \
  --output /app/output/knowledge-graph.json
```

该脚本保留首篇全部节点与边的 ID，追加第二篇证据，且不会把跨篇平行边折叠为一个结论。随后运行完整图谱校验：

```bash
python "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/output/knowledge-graph.json --index /app/work/material-index.json \
  --candidates /app/work/alignment-candidates.json \
  --case-id "$CASE_ID" --output /app/work/graph-validation.json
```

### 5. 实际执行至少三个查询

优先把 `task.md` 或用户提出的问题翻译成 `/app/output/query-plan.json`；不足三个时，补充能检验跨篇对齐、关系方向、来源差异或边界的真实问题。至少一个查询应比较两篇来源；若任务询问未支持关系，保留无命中结果。可用类型为 `find_entity`、`neighbors`、`relation`、`attribute`、`compare`、`path`，参数见 `references/usage.md`。

```bash
python "$SKILL_ROOT/scripts/query_graph.py" \
  --graph /app/output/knowledge-graph.json --queries /app/output/query-plan.json \
  --output /app/output/query-results.json --markdown /app/output/query-results.md
```

不得手工编写或修改 `query-results.json` 的命中结果。无命中仅表示“所供图谱/语料未报告”，不表示普遍不存在；名称歧义应返回候选并要求在查询参数中使用明确节点 ID。若修改图谱，必须重跑全部查询以更新图谱哈希。

用 `source_id` 限定单篇查询。结果的支持短引取自命中的关系或属性，保留节点记录用于展示子图。跨篇对照根据各篇命中关系的短引判定，检查 `comparison_status`。若有 `missing_references`，回到原查询确认对象与范围。

### 6. 导出、终验并组装原契约结果

```bash
python "$SKILL_ROOT/scripts/export_graph.py" \
  --graph /app/output/knowledge-graph.json --output-dir /app/output \
  --basename knowledge-graph
python "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/output/knowledge-graph.json --index /app/work/material-index.json \
  --candidates /app/work/alignment-candidates.json \
  --query-plan /app/output/query-plan.json --query-results /app/output/query-results.json \
  --case-id "$CASE_ID" --output /app/output/validation.json
```

图谱与查询校验必须 `valid=true`。将索引复制到 `/app/output/material-index.json` 供复核。保留 GraphML 可编辑文件、Markdown 可读文件、SVG 和 PNG 预览；若环境无法生成 PNG，保留其他产物并明确记录限制。

`/app/output/result.json` 必须包含原 `output_contract` 的全部字段和正确 `case_id`，不能只给文件路径。若契约没有另行规定，使用以下字段并把实际图谱和完整查询结果嵌入，而不是只引用路径：

- `status`：`success`、`partial`、`unable_to_judge` 或 `failed`；
- `answer`：直接回答任务问题，概述主要图谱发现与边界；
- `sources`：各论文独立来源登记；
- `graph`：完整统一图谱；
- `queries`：至少三个实际执行结果及证据；
- `uncertainties`：未报告、身份未决、关系未决、来源冲突与解析失败；
- `change_records`：新增、合并、保持不同和冲突保留记录；
- `artifacts`：实际存在的输出路径与类型；
- `validation`：最终校验结果。

原契约采用其他字段名时，以原字段为准并进行等价映射，不擅自丢弃字段或增加伪造成绩。写完 `result.json` 后必须再运行契约校验：

```bash
python "$SKILL_ROOT/scripts/validate_result.py" \
  --case /input/case.json --result /app/output/result.json \
  --graph /app/output/knowledge-graph.json --query-results /app/output/query-results.json \
  --graph-validation /app/output/validation.json --output-dir /app/output \
  --output /app/output/result-validation.json
```

`validation.json` 与 `result-validation.json` 均须 `valid=true`。最终检查核对合同字段、类型与枚举、嵌入结果、图谱和查询哈希以及产物存在性。若任一内容变动，按原计划重放查询并重新生成两份报告。最终答复报告状态、节点和边和查询数量、关键不确定性及输出位置。

## 异常与停止条件

- **一篇材料缺失或无法解析**：保留另一篇的部分图谱，`status=partial`，添加 `missing_material` 或 `parse_failure`，不得伪装两篇成功。
- **同一 `paragraph_id` 对应冲突文本**：回到原 JSON/XML 核对，保留冲突并说明采用的实际来源；不要任选方便版本。
- **实体同名但身份不同**：保持两个节点并添加 `kept_distinct`；不得为了提高合并率而合并。
- **数值或结论冲突**：分别保留来源、条件和短引，添加冲突记录；不平均、不投票、不静默择一。
- **查询无结果**：输出 `not_reported_in_supplied_corpus` 和搜索范围，不用外部常识填空。
- **脚本失败**：保留已写检查点和错误报告，定位输入或代码问题后重跑；同一策略两次失败即停止并交付明确的部分结果。
- **PNG 渲染失败**：GraphML、SVG、JSON 和查询结果仍需交付，说明仅预览受限。

## 自查

交付前逐项确认：两篇来源均有节点与关系；根元数据未串用且通过来源元数据比对；节点和边的短引均通过原文匹配，声明的每个来源均有对应段落证据；所有跨篇候选有决定和双来源证据；不同实例未被名称匹配合并；至少三个查询由脚本执行且通过确定性重放和图谱哈希检查；所有冲突与未报告项可见；原输出契约字段完整且 `result-validation.json` 有效；所有声明存在的文件真实存在。
