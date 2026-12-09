# Reviewer Guide（5 分钟离线复核手册）

本手册用于快速核验 `paper-equation-checker` **v2.0.0** 的离线自包含性、运行稳定性、MathML/JATS 还原精度、数值与量纲核验可靠性及生态可复用性。全流程无需联网、无需第三方 `pip` 依赖。

## 1. CLI 冒烟与只读目录防呆（~10 秒）

```bash
python3 scripts/equation_engine.py --help
python3 scripts/equation_engine.py init --help
python3 scripts/equation_engine.py verify --help
python3 scripts/equation_engine.py build --help
```

- 验证要点：全部返回 `exit 0`（兼容 Python 3.9–3.14，`argparse` 无裸 `%`）；因入口首行设 `sys.dont_write_bytecode = True`，**即使不加 `-B` 也不会在 `scripts/` 下生成 `__pycache__` / `.pyc`**（适配只读 `/skills/weekly-skill`）。

## 2. 全量离线回归单元测试（~15 秒）

```bash
python3 -B -m unittest discover -s tests -v
```

覆盖 8 组核心测试：
1. `test_cli_help_and_zero_pycache`：全子命令 `--help` 与零字节码写入校验；
2. `test_mathml_source_formulas_xml_end_to_end`：`source-formulas.xml` + `material.json` 端到端 `init -> build`，严格 `additionalProperties: false` 契约与 `.checkpoint_sha` 清理，`assets/verify-template.json` 直接 `verify` 实跑；
3. `test_mtable_piecewise_and_mmultiscripts_no_crash`：验证 `<mtable>` 矩阵、`<mlabeledtr>`、分段函数 `\begin{cases}` 与 `<mmultiscripts>`（含 `<mprescripts/>`）精确转换且零崩溃；
4. `test_jats_publisher_xml_context_tables_texmath_and_xref`：验证从 `publisher-source.xml` 提取 `<abstract>`/`<sec>/<p>`（排除 `<ref-list>`）、`<table-wrap>`、`<alternatives><tex-math>`、`"where ... denotes ..."` 线索与 `<xref ref-type="disp-formula">` 依赖图；
5. `test_symbol_overloading_and_factor_diagnosis`：验证跨公式符号量纲冲突/定义重载检出、$2\pi$ 与 $\ln(10)$ 常数因子诊断、以及含 `±` 非纯标量安全降级；
6. `test_reproduce_checks_py_actually_runs`：实际通过子进程执行 `/app/output/reproduce_checks.py`，核验数值复算与 `null` 缺失变量拒填 `0`；
7. `test_minimal_demo_fixture_runs_end_to_end`：直接用 `examples/minimal-demo/` 合成样例跑通 `init -> verify -> build`；
8. `test_ablation_passes`：端到端校验 `7/7 PASS` 离线消融基准。

## 3. 同输入离线消融基准（~5 秒，合成样本，非正式评测案例）

```bash
python3 -B benchmarks/run_ablation.py
```

输出 7 组典型痛点（MathML 分式根式、矩阵/分段函数、JATS 上下文与 `<xref>` DAG、符号重载冲突、数值因子诊断与 DoS 防护、拒填 0 与 Unicode 上标 SI 单位、真实缺失分支降级）的逐项量化核验结果。

## 4. 最小合成示例快速体验（~10 秒）

见 [examples/minimal-demo/README.md](examples/minimal-demo/README.md)（内含可直接运行的 `sample-case.json` 与 `sample-formulas.xml`，均明确标注为合成演示数据，非平台正式病例）。

## 5. 代码安全与边界快速核查

- **零 `eval()` / `exec()`**：所有数值与单位解析均通过 `ast.parse(..., mode="eval")` 严格节点白名单完成；幂指数硬限 `|b| <= 200`、底数幅度硬限 `10^150`。
- **单公式异常隔离**：单条畸形 MathML 记入 `parse_failures`（`runtime_blocked`），不中断同文件其余公式解析。
- **零本机路径 / 零凭据**：全部 UTF-8 LF 纯文本，无 `.jsonl` 等不支持静态扩展名。
