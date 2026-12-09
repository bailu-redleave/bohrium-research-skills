# Offline Same-Input Ablation Benchmark (`academic-presentation-architect` v2.0.0)

> **声明**：全部输入为脚本生成的**合成论文段落与合成 OOXML 结构**，仅用于离线核验本 Skill 的确定性工程能力，**不冒充平台正式隐藏案例或正式得分**。

## 运行命令

```bash
python3 -B benchmarks/run_ablation.py
```

## 7 组同输入对照项

1. **`A1_slide_count_and_pacing`**：主体页数与 `target_slide_count` 不符、总时长偏离 `> 12%` 自动捕获。
2. **`A2_bilingual_bigram_jaccard_notes`**：中英双语 Bigram-Jaccard 精准拦截复读讲稿（`> 0.72`），同时避免中文单字重合误判自然口语改写。
3. **`A3_generic_title_and_overclaim`**：拦截 `"Results"` 等纯目录标签标题（A11）及 `tentative` 证据配 `"proves conclusively"` 夸大措辞（A10）。
4. **`A4_slide_numeric_fidelity_and_grounding`**：捕获未字面见于绑定源文本的页内数字 `91.2%`（A9），并跨段提示正确 `suggested_location = P2`（A7）。
5. **`A5_ooxml_bounds_and_overlap_detector`**：纯标准库解析 OOXML `a:xfrm` 精准检出 4:3 画布右溢与 `IoA > 25%` 重叠文本框（A12）。
6. **`A6_selection_matrix_and_qa_export`**：核验 `content-selection-matrix.csv`、`qa-prep.md` 与离线 16:9 HTML 预览完整导出。
7. **`A7_strict_contract_and_checkpoint_clear`**：校验 `result.json` 合同合规且 `.checkpoint_sha` 已正确清除。
