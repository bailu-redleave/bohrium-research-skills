# 合成示意样例（Synthetic Illustrative Examples）

> **声明**：本目录下所有文件均为**虚构合成样例**，仅用于演示 `academic-fidelity-polish` v2.0 的接口、调用流程与边界处理能力，**不属于、也不冒充任何正式评测案例或其答案**。

## 样例清单

1. **英文摘要保真润色（端到端完整流水线）**
   - 原稿：`demo_en_abstract_source.md`（含语法硬错、直译腔、术语别名漂移、缩写首现、显式比较符 `<= 8 ms`、复合单位 `10 mg/kg`、索引标识 `PM2.5`、作者-年份与编号引文、情态限定词及无需修改的保留句）
   - 术语表：`demo_en_abstract_termbase.json`
   - 紧凑补丁：`demo_en_abstract_patch.json`（演示 Agent 仅需写出被修改的单元 ID）
   - 预期改稿：`demo_en_abstract_expected_polished.md`

2. **中英双语/基金片段术语对齐与跨语种核验**
   - 原稿：`demo_zh_grant_bilingual_source.md`
   - 双语术语表：`demo_zh_grant_termbase.json`（含 `canonical` + `canonical_zh` + `full_form` + `abbreviation`）

3. **复杂边界压力样例**
   - 原稿：`demo_adversarial_edge_cases.md`（含 LaTeX 行内/独立公式、美元货币 `$50 ... $80`、代码块、Bohr 引用标记、中英日三语混排及原稿 `TBD` 缺口占位符）

## 一键运行英文摘要示意流程

在技能根目录下执行：

```bash
python3 -B scripts/prepare_manuscript.py \
  --input examples/demo_en_abstract_source.md \
  --termbase examples/demo_en_abstract_termbase.json \
  --style abstract_en \
  --out-dir /tmp/afp_demo

python3 -B scripts/apply_edits.py \
  --source /tmp/afp_demo/source.txt \
  --units /tmp/afp_demo/units.jsonl \
  --patches examples/demo_en_abstract_patch.json \
  --edits-out /tmp/afp_demo/change-log.jsonl \
  --target-out /tmp/afp_demo/polished.md \
  --overwrite

python3 -B scripts/fidelity_audit.py \
  --source /tmp/afp_demo/source.txt \
  --target /tmp/afp_demo/polished.md \
  --edits /tmp/afp_demo/change-log.jsonl \
  --termbase examples/demo_en_abstract_termbase.json \
  --style abstract_en \
  --report /tmp/afp_demo/fidelity-audit.json \
  --render-report /tmp/afp_demo/change-report.md \
  --require-full-coverage \
  --strict-warnings
```
