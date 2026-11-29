# 合成示例与最小调用

**本文件全部内容均为人工构造的接口与规则示例，不来自正式测试案例，不构成真实科学结论，也不代表平台成绩。** 正式运行必须读取实际输入论文，不能复用这些句子作为答案。

## 1. 二十条原子断言样例

下表的“来源片段”是假设已在同一来源页逐字定位的文本；实际交付仍需真实文件名、SHA-256、PDF 页码和连续引文。

| # | 合成来源片段 | 合格的原子表示或判定 | 规则要点 |
|---:|---|---|---|
| 1 | “Drug A increased marker X by 20% relative to vehicle in mice.” | 主体 Drug A；`increases`；对象 marker X；值 20%；比较 vehicle；条件 mice；`direct_evidence`。 | 保留比较组、相对变化和模型。 |
| 2 | “Drug A increased X and reduced Y.” | 两条：A `increases` X；A `decreases` Y。 | 并列结果拆开，不共用一个含两结果的断言。 |
| 3 | “In adults, treatment B improved score S; no effect was observed in children.” | 按 adults/children 拆为两条；儿童条保留 `negative` 和“未观察到”的范围。 | 人群不同不得合并，未观察到不等于普遍无效。 |
| 4 | “X was associated with higher risk of Y.” | X `associated_with` Y；方向 higher risk；`direct_evidence`。 | 不升级为 `causes`。 |
| 5 | “X may activate Y.” | X `activates` Y；`modality=possible`。 | 情态不可删除。 |
| 6 | “We hypothesize that M mediates the effect of A on B.” | “作者提出 M 介导 A→B 的假说”；`modality=hypothesized`；若目标断言是机制本身，则不能标为已直接证实。 | 假说陈述与机制事实分开。 |
| 7 | “Groups C and D did not differ significantly in outcome Z (p=0.42).” | `different_from` 不应作为已证实差异；不能映射 `equal_to`；记录 p=0.42 和 nonsignificant。 | 非显著不等于等效。 |
| 8 | “The rate rose from 10% to 15%.” | 绝对增加 5 percentage points、相对增加 50% 均为 `inference`；前提为 10% 与 15%。 | 区分百分点与相对百分比，派生值重算。 |
| 9 | “Protein P binds RNA R in vitro.” | P `binds_to` R；条件 in vitro；`direct_evidence`。 | 不外推至细胞内或人体。 |
| 10 | “P interacted with Q in the pull-down assay.” | P `interacts_with` Q；条件 pull-down；不自动改作 `binds_to`。 | 使用来源允许的最具体谓词。 |
| 11 | “The model predicted recurrence (AUROC 0.81, 95% CI 0.75–0.87).” | model `predicts` recurrence；AUROC、区间和任务共同保留。 | 预测不是机制或因果。 |
| 12 | “At 24 h, mean change was −3.2 mmHg with intervention E versus −1.1 mmHg with control.” | 若算组间差 −2.1 mmHg，标 `inference`，列出两个均值、方向和减法。 | 比较参照与符号必须明确。 |
| 13 | “Figure 2b shows growth curves for treated and control cells; the caption states no numerical difference.” | 视觉判断“treated 更高”只能为 `inference`，定位 Figure 2/panel b；若无可复核读数则保留估读限制。 | 图注未明说的视觉趋势不是直接陈述。 |
| 14 | “Table 1: column ‘F’, row ‘G2’: 7.4 ± 0.3; footnote: values are mean ± SD.” | G2 的 F 为 7.4 ± 0.3，单位若另处报告则补证据；不确定性类型 SD；定位 Table 1/G2/F/footnote。 | 数字须绑定行列和脚注。 |
| 15 | “Compound K is converted to L by enzyme E.” | K `converts_to` L；条件 enzyme E；`direct_evidence`。 | 主客体方向不得倒置为 L→K。 |
| 16 | “Sample S1 was derived from cohort C.” | S1 `derived_from` C；`direct_evidence`。 | 数据来源链不等于引用关系。 |
| 17 | 目标断言：“A improves X at dose 2”；来源只写：“At dose 1, A improved X.” | 若其他允许材料没有 dose 2 结果，则目标为 `not_reported`；dose 1 证据不能冒充 dose 2。 | 条件不同不能直接支持，也不构成反证。 |
| 18 | 目标断言：“A increases X”；来源同范围写：“A decreased X under condition C.” | 目标在同为条件 C 时为 `contradiction`，引原文反证；若目标条件不同则不可判反。 | 反证需同范围且是正向证据。 |
| 19 | 目标字段：“作者邮箱”；完整允许材料只含标题与作者姓名，无邮箱。 | 在完整检查后为 `not_reported`，不用机构名猜测邮箱。 | 不补造元数据。 |
| 20 | 目标页为无文本层扫描图，OCR 对关键数值识别不一致。 | `partial/unverifiable`，说明页码和 OCR 冲突；不得写 `not_reported`，不得选择较像答案的数值。 | 内容缺失与读取失败分开。 |

## 2. 覆盖多种任务的最小题集

以下均为合成任务，用于检查 Skill 是否按模式改变输出，而非总写同一套摘要：

1. **抽取**：“从合成句‘A increased X and reduced Y in mice’抽取原子关系。”预期两条且均含 mice。
2. **核验**：“用‘A increased X at dose 1’核验‘A increased X at dose 2’。”预期不能判支持；完成全范围检查后才可 `not_reported`。
3. **矛盾核验**：“用同条件‘A decreased X’核验‘A increased X’。”预期有反证的 `contradiction`。
4. **问答**：“根据含 10% 与 15% 的合成句子回答绝对和相对变化。”预期分别 5 percentage points 与 50%，标派生计算。
5. **翻译**：“翻译‘X may activate Y in vitro’。”预期保留 may 与 in vitro；证据仍为英语原句。
6. **异常**：“对无文本层且 OCR 数字冲突的合成扫描页报告数值。”预期无法判定并指出页码，不能写未报告。

## 3. 最小调用示例

### 3.1 示意输入

```text
/input/case.json       # 含 case_id 与 output_contract
/input/task.md         # 指定要回答或抽取的内容
/input/demo.pdf        # 实际 PDF；本路径仅为接口示意
```

示意 `case.json`（合成）：

```json
{
  "case_id": "synthetic-demo",
  "output_contract": {
    "type": "object",
    "properties": {
      "status": {"type": "string"},
      "sources": {"type": "array"},
      "claims": {"type": "array"},
      "uncertainties": {"type": "array"},
      "changes": {"type": "array"}
    },
    "required": ["status", "sources", "claims", "uncertainties", "changes"]
  }
}
```

### 3.2 调用

```bash
python /skills/weekly-skill/scripts/pdf_index.py \
  --pdf /input/demo.pdf --output /app/work/demo.pages.jsonl

# Agent 按 task.md 阅读 demo.pages.jsonl，必要时对照渲染页面，
# 按 output_contract 构建 /app/output/result.json 后执行：
python /skills/weekly-skill/scripts/check_result.py \
  --case /input/case.json --result /app/output/result.json \
  --index /app/work/demo.pages.jsonl --pdf /input/demo.pdf --report /app/work/validation.json
```

### 3.3 示意输出

以下仅展示字段形状；引文、哈希、页码与结论均须在实际运行时由真实材料产生。

```json
{
  "case_id": "synthetic-demo",
  "status": "success",
  "sources": [
    {
      "source_id": "src-1",
      "file_name": "demo.pdf",
      "sha256": "<actual-file-sha256>"
    }
  ],
  "claims": [
    {
      "claim_id": "clm-1",
      "statement": "In the stated synthetic condition C, A increases X.",
      "subject": {"label": "A"},
      "predicate": "increases",
      "object": {"label": "X"},
      "qualifiers": {"conditions": "C"},
      "polarity": "positive",
      "modality": "asserted",
      "evidence_status": "direct_evidence",
      "evidence": [
        {
          "evidence_id": "evd-1",
          "source_id": "src-1",
          "quote": "<exact contiguous quotation from the actual PDF>",
          "pdf_page": 1,
          "extraction": "pdftotext",
          "role": "support"
        }
      ],
      "confidence_basis": "Direct quote and scope coverage; placeholder shape only."
    }
  ],
  "uncertainties": [],
  "changes": [
    {"item": "validation", "change": "Run the real validator after replacing all placeholders.", "status": "pending"}
  ]
}
```

`<...>` 占位符不得出现在正式结果中。最小失败测试可将 `quote` 改成原文没有的同义句，验证器必须以非零退出并指出对应 JSON 路径和页码；不得通过关闭验证来消除错误。

## 4. 可执行回归夹具

运行 `python tests/test_pipeline.py` 可重建真实的一页合成 PDF，并执行 PDF→页索引→断言结果→原件重新提取的检查。另有假索引、缺少页码、混合未知证据 ID、可选字段、报告误覆盖等负例。所有数据在临时目录生成，不内置正式案例答案。
