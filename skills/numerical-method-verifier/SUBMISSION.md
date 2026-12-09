# 作品说明（SUBMISSION）— `numerical-method-verifier` v3.0.0

## 一、好任务：解决什么真实科研问题，为什么值得做

在论文数值方法复现与指标验算中，基础 Agent 常出现四类致命失真：
1. **纸面估算代替真实运行**：只读代码就口头判断“可以复现”，未在当前环境实际运行全部候选数值脚本，也没有验证多次运行是否确定。
2. **参数口径混淆**：论文正文、附录与代码默认值不一致时，未显式区分“论文明确给出（`paper_specified`）”“代码推断（`code_inferred`）”与“自行设定（`user_chosen`）”。
3. **容差算错或归因空泛**：未按事前容差（`abs_tol` / `rel_tol`）精确复算绝对/相对偏差，超差时只笼统归咎于“数值波动”，未能落到具体公式、参数、环境、种子或数据口径。
4. **越界宣称复现范围**：把组织方提供的合成试验或候选数值脚本夸大为“原作者代码、物理实验或全量 PMLB 复现”，悄悄省略缺失的原始数据与原始仓库。

本 Skill 聚焦**参数/代码/指标验算与差异归因**子场景，将“材料盘点 → 环境快照 → 实跑候选脚本与重复性检验 → 参数对齐 → 事前容差精确复算 → 差异归因 → 有边界的分级结论”沉淀为可复跑的确定性验证闭环。

## 二、好作品：核心流程、输入输出与适用条件

- **极简三步工作流**（Python 3.9+ 纯标准库引擎，调用沙箱已有科学计算库实跑候选方法）：
  1. `repro_engine.py init`：捕获真实运行环境快照（`env-snapshot.json`），对 `/input/` 候选 `.py` 脚本做 AST 静态盘点（导入库、函数签名、默认常量、CLI 参数、随机种子）并切分论文与数据表，输出 `case-brief.md`、`repro-spec.starter.json` 与早期 `partial` 检查点。
  2. `repro_engine.py run`：在隔离工作目录实际执行包内每一份候选数值方法，默认 `--repeats 2` 做重复确定性检验，自动提取 stdout/JSON 产物中的数值指标与文件 SHA-256，生成不可篡改运行回执 `/app/work/runs/run_<label>.json`。
  3. `repro_engine.py build`：执行 **10 项确定性审计**（真实回执校验、环境快照完备性、参数三类来源校验、事前容差绝对/相对误差独立复算、超差项归因覆盖、**合成试验越界声明拦截**、**缺失原始仓库/数据显式保留校验**、分级结论一致性、5 级原文短引对齐、严格 `output_contract` 校验），交付 `result.json`、`reproducibility-report.md`、`metric-comparison.csv`、`parameter-alignment.csv`、`discrepancy-attribution.csv`、`env-snapshot.json`、`run-receipts.json` 与 `validation.json`。
- **适用条件**：适用于带论文说明与候选数值脚本/数据表的参数、代码、指标验算与差异归因；缺依赖、运行报错或缺失原始仓库/数据时诚实记录并分级降档，不伪造数据或结果。

## 三、好效果：本地合成对抗探针与端到端对照验证

> 说明：以下仅为本包自带合成双求解器示例及对抗探针（`benchmarks/run_ablation.py` 与 `tests/test_workflow.py`）的确定性自检结果，非平台正式测评分数；正式对比分数由平台在固定隐藏案例上统一评测产生。

在 6 组本地合成对抗探针中（涵盖：未实跑伪造回执、事前容差算错 `within_tolerance`、超差指标缺失归因、把合成试验越界宣称为“完全复现原作者/全量 PMLB”、缺失原始数据仍给无限定 `reproducible`、非法参数来源标签），`repro_engine.py build` 实现 **100% 确定性拦截（6/6 PASS）**；并在双候选数值求解器（RK4 达标 vs 显式 Euler 超差）端到端测试中以严格模式（`--strict`）0 错误 0 警告通过。
