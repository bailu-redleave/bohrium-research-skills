# 真实论文 20 条断言样例（示例 / EXAMPLE，非正式案例答案）

- 论文：Tobias Kuhn et al. *Nanopublications: A Growing Resource of Provenance-Centric Scientific Linked Data*. arXiv:1809.06532v1 [cs.DL], 18 Sep 2018（arXiv 元数据另注明 In Proceedings of IEEE eScience 2018；PDF 本身未印 DOI，故样例中 `doi` 为 null）。
- 获取：`curl -L -o 1809.06532v1.pdf https://arxiv.org/pdf/1809.06532v1`，sha256 `1fc89a328f149cba9509ff05b24c314abb73611d896f9d5a5f137affa998da7c`。PDF 未随包分发。
- 文件：`draft.json`（Agent 写的语义部分）→ `output/result.full.json`（npe.py 计算的完整结果）、`output/nanopubs.trig|jsonld`、`output/claims.jsonl`；`claims-table.md` 为人读表格。
- 覆盖：数值断言（has_value，含空格分组大数）、多证据断言（C08 范围 + 数值）、背景引用（C15 `background` + `[13]`）、比较（C16 greater_than / C17 less_than）、推测语气（C18 `possible`）、否定（C19 `negative`）、派生计算（C20 `indirect` + calc）、未报告项（头图三元组数、论文 DOI）。
- 复现：`python3 scripts/npe.py index --input 1809.06532v1.pdf --work /tmp/wA && python3 scripts/npe.py build --draft examples/real-paper-1809.06532/draft.json --work /tmp/wA --out /tmp/wA/out/result.json`。
