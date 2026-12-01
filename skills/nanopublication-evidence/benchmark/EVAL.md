# 自测评估（Self-test，非平台官方成绩）

> 本文所有数字来自开发者在公开 arXiv 论文上的**自测**；"基线"是开发者**模拟**的无 Skill Agent 典型输出（`baseline_output.json`，文件内已标注），不是平台白板，也不代表平台评分。复现：`bash benchmark/reproduce.sh`（下载两篇 PDF 并校验 sha256 后全自动重跑）。

## 1. 材料

| 代号 | 论文 | PDF sha256 | 特点 |
|---|---|---|---|
| A | Kuhn et al., *Nanopublications: A Growing Resource of Provenance-Centric Scientific Linked Data*, arXiv:1809.06532v1 (2018) | `1fc89a32…98da7c` | 双栏 IEEE、罗马数字表号、大数字用空格分组、无论文 DOI（仅有软件 Zenodo DOI） |
| B | Vaswani et al., *Attention Is All You Need*, arXiv:1706.03762v7 (NIPS 2017) | `bdfaa68d…df697` | 表格数值、章节号与标题分行、**摘要/表 2（41.8）与 6.1 节正文（41.0）EN-FR BLEU 不一致** |

任务见各目录 `task.md`。Skill 侧 draft 由开发者按 SKILL.md 流程撰写（相当于"加载 Skill 的 Agent"），之后全部定位/核验/QC/导出由 `npe.py` 完成。

## 2. 同一确定性检查下的对照（`benchmark/compare.py`）

| 指标 | A 基线 | A Skill | B 基线 | B Skill |
|---|---:|---:|---:|---:|
| 断言数 | 7 | 20 | 6 | 11 |
| 平均每条词数 | 19.0 | 13.6 | 20.3 | 17.2 |
| 超过 30 词的断言 | 14.3% | 0% | 16.7% | 0% |
| 复合断言（启发式） | 14.3% | 0% | 0%* | 18.2%** |
| 引文在原文逐字可找到 | 85.7% | 100% | 50.0% | 100% |
| 引文在所标页码 | 85.7% | 100% | 50.0% | 100% |
| 断言中的数字不在自身证据里 | 14.3% | 5.0%*** | 16.7% | 9.1%*** |
| 12 项字段覆盖满的项数（主体/谓词/对象/段落/行/证据类型/置信依据/断言级来源/稳定 ID…） | 3/12 | 12/12 | 3/12 | 12/12 |
| 运行状态 / 未报告清单 / 冲突清单 | 无 / 无 / 无 | 有 / 2 项 / 0 | 无 / 无 / 无 | 有 / 0 / 1 项 |
| 元数据逐字段依据 | 无（DOI 来自记忆，PDF 中不可见） | 有 | 无 | 有 |
| RDF 导出（TriG + JSON-LD，rdflib 解析通过） | 无 | 有 | 无 | 有 |

\* 启发式漏检：基线 B 第 1 条把 EN-DE 与 EN-FR 两个结果塞进一句，按人工判断属于复合断言。
\** compare.py 的"≥3 个逗号"规则把两条带长限定语的单关系断言计为复合，属误报；保留原始数字不作修饰。
\*** 均为 `evidence_type=indirect` 的派生值（A-C20 16.2%、B-C11 1.0 s/step），推导与 `calc` 由脚本重算核验。

**基线的实质性错误（人工核对）**：B 基线第 5 条把摘要中的 41.8 写成正文第 8 页的引文（原文为 41.0），且未发现摘要/正文不一致；第 3 条用省略号拼接两句；A 基线第 3 条用省略号拼接、第 6 条把"100 times more extreme"（相对 LIDDI）与 LOD Laundromat 的命名图数混成一句；两份基线都给出 PDF 中不存在的 DOI/会议信息而无依据。Skill 版本由 `R04_value_conflict` 与 `conflicts` 显式记录 41.8 vs 41.0（3 处证据均已定位）。

## 3. 断言核验模式（A，`verification_draft.json`）

| 目标 | 判定 | 置信度 | 说明 |
|---|---|---|---|
| prov 在 98.95% 的 nanopub 中出现 | supported | high | 两条证据分别覆盖范围（provenance graphs, predicate position）与数值 |
| 服务器网络有 20 台服务器 | contradicted | high | 反证 "fifteen server instances"（role=refutes）；Q07 对 contradicted 不误报 |
| 头图三元组数 58 501 805 | not_reported | medium | 写明 search_scope；只能由总数相减推得，不作为直接事实 |
| CC 许可证占主导、多为 CC BY 3.0 | supported | high | — |

## 4. QC 规则捕获的真实问题（开发过程中实际触发）

- `Q05_quote_not_found`：引文 "…nine countries" 在原文为 "nine countries1"（脚注标记粘连）→ 修正边界规则后通过。
- `Q07_number_not_in_evidence`："fifteen" 与 15 的对应 → 增加数字词归一化；"WMT 2014" 仅出现在段落上下文 → 降为 `Q07_number_from_context` 并提示补上下文引文。
- 元数据嗅探：A 的首个 DOI 是 Figure 1 中的 Zenodo **软件** DOI；脚本把它放入 `doi_candidates`（`data_like=true`）而不写成论文 DOI。
- 版式：B 的 "3.1" 与 "Encoder and Decoder Stacks" 分行、表格数字被识别为标题（"28.4 EN-FR"）→ 已修正章节识别规则并加回归测试。

## 5. 稳定性与效率

- 同一 PDF + 同一 draft 连续运行 3 次：`result.full.json` 与 `nanopubs.trig` 的 sha256 完全一致（固定 `created`/`SOURCE_DATE_EPOCH`）。
- 单篇 15 页 PDF：index（含 `--layout`）+ build 合计约 0.5 s。
- Agent 侧标准流程 8–13 次工具调用（index 1、阅读 2–4、find 0–3、写 draft 1、build 1–3、check 1），在平台 64 次请求 / 900 s 预算内留有余量；定位、页码、行号、哈希、ID、来源字段、导出均无需人工补录。
- 单元测试：22 项离线测试（含合成 PDF：文本页、无文本层扫描页、跨页引文），`python3 -m unittest discover -s tests -v`。

## 6. 局限

- 基线为模拟，未在平台上实际运行；平台三个固定案例的表现以官方评测为准。
- 复合/过宽、主体混淆、关系类型等语义检查是启发式（召回优先，给 warning 不阻断），不能替代人工语义复核。
- 表格单元格的行列对应依赖 `-layout` 文本与人工确认；复杂合并单元格、图中数值仍需人工或 indirect 标注。
- 未内置 OCR 引擎；无 tesseract 时扫描件只能报告 partial/undeterminable。
