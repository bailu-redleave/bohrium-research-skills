---
name: bilingual-term-bank-architect
description: Bilingual domain terminology bank engine (writing25-input@1.0) supporting build, audit, and maintain modes with bundled IUPAC porous-materials reference bank (`data/`). Emits all 7 contract files plus `raw/` mirror, enforces verbatim excerpt quote grounding, existing term_id lineage preservation, honest pending routing, and non-blocking convergence.
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib"
---

# 科研写作｜专业领域中英术语库建设引擎（v2.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。支持 `build` / `audit` / `maintain` 三模式，自带材料领域已积累参考术语库（`data/`）供 C01 成果核验，运行时按 `init` → 编制规格 → 非阻断 `build` 2 步完成交付。

## 四条不可违背的红线
1. **逐字原文证据零转述**：`evidence.json` 的 `quote` 必须逐字取自来源原文 `excerpts`，严禁写入编者转述。
2. **宁缺毋滥、绝不凑数**：仅关键词共现或存在定义冲突的条目必须转入 `pending.json` 并说明缺口。
3. **旧表 `term_id` 谱系可追踪**：`audit`/`maintain` 模式保留原 `term_id`，合并或修订在 `changes.json` 记录 `before`/`after`、去向与理由；即使为空也输出空数组文件。
4. **7 份契约文件 + `raw/` 原始镜像齐备**：输出 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md` 及 `/app/output/raw/` 原始输出镜像。

## 第 1 步：加载 `input.json`、来源摘录、旧表与变更请求（`init`）

```bash
S=/skills/weekly-skill/scripts/term_bank_engine.py
python3 "$S" init --case /input/input.json --input /input --work /app/work --output /app/output
cp /app/work/termbank-spec.starter.json /app/work/termbank-spec.json
```

（若入口为 `/input/case.json`，引擎会自动回退读取；`audit`/`maintain` 模式已自动预填已有 `terms`、`sources` 与 `evidence`。）阅读 `/app/work/corpus-digest.md`，核对 `mode`、`scope`、`target_term_count`、`existing_library` 与 `change_requests`。

## 第 2 步：编制规格并执行非阻断校验与 7+1 交付（`build`）

完善 `/app/work/termbank-spec.json`（每条术语含 10 个规范字段；每条证据含 8 个规范字段且 `support_type` 仅限 `term_usage`/`definition`/`bilingual_mapping`；变更写明 `before`/`after`/`reason`），运行默认非阻断构建（`rc=0`，问题写入 `validation.json` 供定点修正后重跑至 `BUILD PASS`）：

```bash
python3 "$S" build --spec /app/work/termbank-spec.json --case /input/input.json \
  --input /input --work /app/work --output /app/output
python3 /app/output/verify_term_bank.py /app/output
```

最终回复简明汇总：模式、收录数/待补证数、逐字证据与变更记录要点、`raw/` 镜像及 `/app/output/` 交付清单。
