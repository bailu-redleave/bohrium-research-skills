# Scientific Data Cleaner (`scientific-data-cleaner` v1.3.0)

Zero-dependency Python 3.9+ declarative scientific data cleaning, encoding/unit/dedup/sentinel repair, cell-level audit logging, and zero-drift quality report reconciliation engine.

## Quick Start

```bash
python3 scripts/clean_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/clean_work \
  --output /tmp/clean_out

python3 scripts/clean_engine.py build \
  --spec assets/clean-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/clean_work/material-index.json \
  --work /tmp/clean_work \
  --output /tmp/clean_out --strict

python3 /tmp/clean_out/reproduce_clean.py --output-dir /tmp/clean_out --input-dir examples/minimal-demo
```

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```

## Scope & Limitations

- Built for published aggregate table transcriptions with injected storage/encoding faults, data dictionaries, per-metric unit/QC rules, and explicit cleaning workorders.
- Never modifies `/input/`, never silently imputes missing/invalid values with mean/median/0, and never infers raw population statistics.
- Does not perform hypothesis testing, statistical modeling, or publication plotting.

## 本版复核

Python 标准库。单位语义与重复判定仍需原始数据字典。

构造四条记录，保留两条主键不完整的记录，仅合并一条明确重复，输出三条。斜线日期与带单位数值分开识别。

运行方法与最新参数以 SKILL.md 末节为准。

## 边界测试

新用例区分 mW 与 MW，保留有前导零的标识符和同键冲突记录。检查额外字段、重命名冲突及真零越界。

~~~bash
python3 -B -m unittest discover -s tests -p test_stress.py -v
~~~
