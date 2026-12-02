# 异常处理、边界场景与稳定性操作手册

本手册覆盖实际科研润色与评测中高频出现的 9 类高风险异常场景，确保在复杂输入下不崩溃、不瞎编、不漂移。

## 1. 超长文本与多章节稿件

- **策略**：用 `prepare_manuscript.py --input ch1.md ch2.md ... --out-dir /app/work` 一次生成全局 `source.txt`、全局连续编号 `units.jsonl` 与跨章节 `diagnostics.json`。
- **分批与早落盘**：先统一锁定全篇术语表 `termbase.json`，再按章节（例如每次 30–50 个单元）增量追加 `edits-patch.jsonl`，每完成一章即可运行 `apply_edits.py --overwrite` 落盘阶段性可编辑改稿，防止超长任务因超时丢失已做工作。
- **终审**：全部章节完成后，对完整 `source.txt` 与完整 `polished.md` 跑一次全量 `fidelity_audit.py --require-full-coverage --strict-warnings`。

## 2. 编码损坏、BOM 与乱码（Mojibake）

- `text_extract.py` 强制严格 UTF-8/UTF-8-SIG 解码并检测 NUL 字节、`U+FFFD` 替换符、异常控制字符与常见乱码序列。
- **严禁静默容错**：若原文件 UTF-8 严格解码失败（退出码 `2`），立即停止强行改写，向用户与 `result.json` 报告具体文件名、错误字节偏移，标记 `execution_error` / `material_missing`，绝不使用 `errors="ignore"` 丢字节继续。
- 若文件可解码但 `diagnostics.json` 报告含 `U+FFFD` 或疑似乱码，仅润色确认健康的段落；疑似乱码句保持原样 `keep` 并标记 `needs_human_review`。

## 3. 公式、代码、表格与引用混杂（LaTeX / Markdown / Bohr）

- `prepare_manuscript.py` 自动将 YAML frontmatter、代码围栏、独立数学块（`$$...$$`、`\[...\]`、`\begin{equation/align/...}`）、LaTeX 前言、表格分隔线与参考文献条目设为 `protected: true`。
- `apply_edits.py` 默认拒绝修改 `protected: true` 单元（除非任务明确授权并显式传 `allow_protected_edit: true`）。
- 行内公式（`$x=y$`、`$p < 0.05$`）、行内代码、URL/DOI、LaTeX `\cite[...]{...}` 与 Bohr 标记（`[[cite:...]]`/`[[ref:...]]`/`[[img:...]]`）原地保留；系统智能区分货币金额（`$50 million ... $80 million`）与数学公式，避免误报。

## 4. 中英日等多语种混排

- `prepare_manuscript.py` 为每个单元标注 `language`（含专门的日语假名检测：`ja`、`mixed_en_ja`、`mixed_cjk_en_ja`）。
- **范围隔离**：仅处理任务明确指定的目标语言与章节；非目标语种（例如中文论文中的日文文献题录、英文稿中的德/日专名引语）保持 `keep`，并在 `change-report.md` 说明保留依据。
- 若双语/多语边界不清，保守保留非目标语种并标 `needs_human_review`。

## 5. 术语表内部冲突

- 当用户或合并后的术语表出现四类结构冲突之一时（别名多归属、规范词互为别名、同一规范词多定义、同一缩写多全称），`prepare_manuscript.py` 与 `fidelity_audit.py` 均会显式列出 `termbase_conflict`。
- **处置**：对存在冲突的词条，不执行静默猜测或强制覆盖；保留原稿写法，在对应单元的 `uncertainty` 与 `result.json` 中标记 `needs_human_review` 并列出冲突明细；其余无冲突术语继续正常统一。

## 6. 目标文体或期刊风格不明

- 若任务既未给出目标期刊指南也未说明体裁（如论文 / 基金 / 审稿回复），将 `--style` 设为 `auto`（最小编辑保守模式）：
  - 仅修正明确语法、拼写、标点、搭配硬错误与显而易见的直译病句；
  - 保留原稿人称（`we`/客观主语/“本文”）、英美拼写倾向（若全篇本已统一）、图表称呼习惯与整体结构；
  - 将“目标文体未指定，已按保守最小编辑处理”写入不确定性说明（`needs_human_review`）。

## 7. 原稿自身材料缺失或内部事实矛盾

- `diagnostics.json` 的 `source_gap_radar` 会自动提示原稿中的 `TBD`/`TODO`/`[?]`/`待补充` 占位符、超出参考文献条数的悬空编号引用以及跨节出现的多个不同样本量 `n = ...`。
- **绝不擅自“帮作者改对数据”或补全缺失数值/引文**：原样保留原稿内容，将缺失占位符标为 `material_missing`，将疑似跨节数据矛盾标为 `needs_human_review` 并定位涉及的全部单元 ID。

## 8. 多次重复润色防漂移

- 重复运行或迭代返修时，**始终从最初的只读原文快照 `/app/work/source.txt` 和同一份 `units.jsonl` + 事实底账重新生成补丁**，绝不把上一轮润色稿当作新的“原文”再次润色（避免多轮叠加造成语义渐进漂移与溯源断裂）。

## 9. DOCX / PPTX / 预览产物与工具缺失

- 读取 `.docx` 原稿时，`text_extract.py` 使用 Python 纯标准库（`zipfile` + `xml.etree.ElementTree`）提取段落、标题、表格与脚注，零第三方依赖。
- 若任务要求回写可编辑 `.docx`/`.pptx` 及 PDF/PNG 预览，须使用环境实际可用的真实库/工具生成可打开文件并校验存在；若容器缺少对应转换工具，完整保存可编辑 Markdown/LaTeX、JSONL 与修改对照报告，在 `result.json` 中如实以 `execution_error` 报告未生成的衍生格式，绝不虚报完成或用假文件占位。
