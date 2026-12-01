# 最小调用示例（示例 / EXAMPLE — 合成材料，非正式案例，非预制答案）

```bash
cd examples/minimal-invocation
python3 ../../scripts/npe.py index --case input/case.json --input input --work work --output output/result.json
#   -> index_stdout.json（来源、元数据线索、read 文件路径、draft 骨架、早期 checkpoint）
#   Agent 阅读 work/read/src-1.txt，写 draft.json（本目录已给出示例 draft）
python3 ../../scripts/npe.py build --case input/case.json --draft draft.json --work work --out output/result.json
#   -> build_stdout.json（状态、计数、errors/warnings）
python3 ../../scripts/npe.py check --case input/case.json --result output/result.json --work work
```

示意输出（`output/`，标注为示例）：
- `result.json`：按 `input/case.json` 的 output_contract 映射后的最终结果（保留合同全部字段与 case_id）。
- `result.full.json`：完整规范化结果（定位、QC、置信依据、来源元数据、np_uri、content_hash）。
- `nanopubs.trig` / `nanopubs.jsonld`：每条断言一个 nanopublication（Head/assertion/provenance/pubinfo）。
- `claims.jsonl`：扁平断言。

示例展示了：并列句拆分（C1/C2）、推测语气（C3 `modality=suggested`）、否定与人群限定（C4 `polarity=negative`, juvenile mice）、缺失标识符被列为不确定项（R03）。
