# 质量检查规则（npe.py qc_claim / build）

全部规则是确定性的：同一 draft + 同一原件 → 同一结果。`error` 使状态为 partial 且置信度 low；`warning` 使置信度最高 medium；`info` 仅提示。

| 规则 | 级别 | 判定逻辑（可复现） | 处理 |
|---|---|---|---|
| Q01_missing_statement | error | statement 为空 | 补 statement |
| Q02_unknown_predicate | error | predicate 不在 relations.json 或 external_vocabulary | 改用词表 id |
| Q02_negated_predicate | error | predicate 以 `does_not_` / `not_` / `no_` 开头（自造否定谓词） | 改用基础谓词 + `polarity: "negative"` |
| Q02_other_without_note | warning | predicate=other 且无 predicate_note | 写说明或换谓词 |
| Q03_missing_subject / object | error | subject.label 为空 / object 无 label 且无 value | 补主体/对象 |
| Q03_unresolved_anaphora | warning | subject.label 为裸代词或泛指（`It`/`This`/`They`/`The study`/`该研究`/`我们` 等） | 消解为具体实体，原文词放 `source_term` |
| Q04_no_evidence | error | evidence_type 为 direct/indirect 或 verdict 为 supported/partially/contradicted，但没有 evidence | 补证据或改 none/not_reported |
| Q04_contradiction_role | warning | verdict=contradicted 但无 role=refutes 的证据 | 标出反证 |
| Q04_scope_missing | warning | verdict 为 not_reported/undeterminable 且无 search_scope | 写查找范围 |
| Q04_verdict_evidence_mismatch | warning | 有 direct 证据却判 not_reported/undeterminable | 复核判定 |
| Q05_quote_not_found | error | 规范化（NFKC、去空白、统一引号破折号、可选去字母间连字符）后在原文找不到，或命中处切断了单词/数字边界（`5.5` 嵌在 `15.5` 中） | 按 nearest 提示复制原文 |
| Q05_unknown_source | error | source_id 不存在 | 改为 sources 中的 id |
| Q05_quote_too_short | error | 规范化后 < 4 字符 | 引更长的片段 |
| Q05_ellipsis_quote | error | 引文含 `...` / `…` | 拆成多条连续引文 |
| Q05_ambiguous_quote | info | 引文在原文出现多次 | 提供 page 提示 |
| Q06_evidence_not_minimal | warning | 引文 > 60 词或 > 2 句 | 缩短到最小充分片段 |
| Q06_ocr_evidence | warning | 证据来自 OCR 页 | 对照页面图像 |
| Q07_number_not_in_evidence | error(direct)/warning | statement、object.value、qualifiers 中的数字（忽略图/表/章节编号；支持 "10 803 231"、"10,803,231"、"fifteen"）既不在引文也不在引文所在段落 | 补含该数字的证据或改正数字 |
| Q07_number_from_context | warning | 数字只出现在引文所在段落 | 加一条 role=context 短引文 |
| （说明） | — | Q07 对 verdict 为 contradicted / not_reported / undeterminable 的断言不执行：被核验断言里的数字本来就可能与原文不符 | — |
| Q07_indirect_without_derivation | warning | indirect 无 derivation | 写推导 |
| Q08_over_broad | warning | statement > 45 词 | 拆分 |
| Q08_compound_claim | warning | 含分号，或 ≥3 个结果动词，或 ≥2 个结果动词且有 and/while/but | 拆成多条 |
| Q08_scope_inflation | warning | 断言含 all/always/never/proves 等而证据没有 | 缩窄范围 |
| Q09_modality_mismatch | warning | 证据含 may/might/suggest/likely/hypothes… 而 modality=asserted | 改 modality |
| Q09_polarity_check | info | 证据含否定词而 polarity=positive | 确认极性 |
| Q09_negative_without_cue | warning | polarity=negative 但证据无否定词 | 复核 |
| Q10_relation_type_mismatch | warning | 因果/机制谓词，但证据只有关联措辞且无因果措辞（支持中英文） | 改 associated_with 等 |
| Q10_nonsignificance_as_equivalence | warning | `predicate=equal_to` 但证据仅报告无统计学显著差异（`not significant`/`p > 0.05`/`无统计学显著`） | 改为 `different_from` + `polarity=negative` 并记 p 值 |
| Q10_relation_maybe_too_weak | info | 关联谓词但证据有因果措辞 | 考虑更具体谓词 |
| Q10_missing_comparator | warning | 比较类谓词无 comparator 且无对象 | 补比较对象 |
| Q10_missing_value | warning | has_value 无 object.value | 补数值 |
| Q11_subject/object_not_in_evidence | warning（段落内也没有）/ info（段落内有） | 主体/对象的实词（中英文）在引文中命中 < 50% 且 < 2 个；`source_term` 也算 | 写 source_term 或加指代消解证据（防主体混淆） |
| Q12_background_claim | info | claim_kind=background 且无 cited_reference | 标引用编号 |
| Q13_duplicate_claim | warning | content_hash 相同 | 合并（保留全部证据）或区分条件 |
| Q14_calc_invalid / mismatch | error | calc.expression 非纯基础算术（安全 AST 求值，禁止 `**`），或重算结果与 result 差距 > 容差（默认 0.5% 或末位半个单位） | 改正计算 |
| Q14_calc_operand_unsupported | warning | 算式中的数字既不在证据也不在 constants | 补证据或声明常量 |
| Q14_calc_missing | info | indirect 推导含数字但无 calc | 加 calc |
| Q15_target_* | error | 启用 `--verification-targets` 时缺目标、重复目标、篡改原目标陈述或子断言回链错位 | 保留原 `target_id` 与原 `statement` |
| R01_source_unreadable | error | 原件提取失败 / 无文本层 / 空文本 | OCR/渲染复核或报告 undeterminable |
| R02_empty_pages | warning | 部分页无文本层 | 说明受影响页，可 `--render-suspect` |
| R02_garbled_pages | warning | 部分页出现乱码替换符 `\ufffd` 或私有区字形比例 ≥ 5% | 渲染页面图像复核或标 `partial/undeterminable` |
| R03_metadata_missing | warning | 缺 title/authors/year/标识符 | 从原文补；没有就保持 null |
| R04_value_conflict | warning / info（已在 conflicts 声明） | 同主体、同对象、同 task/condition、同单位的 has_value 断言数值不同 | 写入 conflicts 或区分范围 |
| R05_directional_conflict | warning / info（已在 conflicts 声明） | 同主体、同对象、同范围的两条断言极性相反或谓词互为反义（如 `increases` vs `decreases`） | 写入 conflicts 或区分条件范围 |

置信度：`high` = 全部证据核验 + 无 warning/error + direct；`medium` = indirect、有 warning、OCR、hypothesized 或 partially_supported；`low` = 有 error 或无证据。

## 置信度与 verdict

核验模式下（有 verdict）置信度表示**判定**的可靠程度，而非断言本身为真：contradicted 且反证引文已逐字核验 → high；not_reported 且写明 search_scope → medium（无 scope → low）；undeterminable → low。抽取模式下按证据类型与 QC 结果：direct + 引文核验 + 无 error → high；indirect 或有 warning → medium；未核验或有 error → low。`confidence_basis` 记录具体依据。
