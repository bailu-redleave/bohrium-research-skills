# 最小调用示例（仅为示意样例，非正式评测案例）

> **声明**：本目录内容为完全合成的最小教学与接口示意样例，用于展示 `tex_audit.py`、`tex_build.py` 与 `tex_verify.py` 的完整调用流程与输出结构，**不代表也不冒充任何正式评测案例或白板结果**。

## 样例包含内容

- `source_notes.md`：合成科研事实底稿（包含精确指标 `94.7%`、`12.3 ms`、`1.45e-4` 及 1 条参考文献信息）。
- `project/main.tex`：刻意植入 6 类常见学术 LaTeX 缺陷的待修稿件：
  1. 宏包加载顺序错误：`cleveref` 加载在 `hyperref` 之前。
  2. 数学公式缺陷：`align` 末尾多余 `\\` 且存在未闭合 `\left(`。
  3. 表格列算术错配：声明 3 列 `{l|r|r}`（与 `booktabs` 混用竖线），第 2 行出现 4 个单元格（多余 `&`），且用 `\resizebox` 包裹。
  4. 浮动体标签顺序错误：`\label{tab:perf}` 写在 `\caption{...}` 之前。
  5. 引用拼写错误：`\cite{chen2024fastt}` 与 `refs.bib` 中的 `chen2024fast` 差 1 个字母。
  6. 数值遗漏：`source_notes.md` 中的 `1.45e-4` 未写入正文，`94.2%` 与底稿 `94.7%` 不一致。
- `project/refs.bib`：含重复键及标题中未转义的 `&`。
- `illustrative_output.json`：标注为**示意输出**的 `result.json` 结构示例。

## 最小调用步骤

在 Skill 根目录执行：

```bash
# 1. 编译前一次性静态审计（无需 TeX 发行版即可秒查全部 6 类问题）
python3 -B scripts/tex_audit.py \
  --project examples/minimal_case/project \
  --input examples/minimal_case \
  --report /tmp/minimal-audit.json

# 2. 数值与来源保真核查（无需 TeX 即可发现 94.7% 遗漏、1.45e-4 遗漏及 94.2% 未溯源）
python3 -B scripts/tex_verify.py \
  --source-dir examples/minimal_case/project \
  --fact-files examples/minimal_case/source_notes.md \
  --report /tmp/minimal-fidelity.json

# 3. 修复后（在已安装 TeX Live 的环境中）执行干净编译与环境锁生成
python3 -B scripts/tex_build.py \
  --project /path/to/repaired_project \
  --main main.tex \
  --build-dir /tmp/minimal-build \
  --report /tmp/minimal-build/build-report.json \
  --clean --deterministic --verify-repro
```
