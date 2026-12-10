# SUBMISSION — 论文返修与逐条审稿回复引擎（`manuscript-revision-rebuttal` v3.0.0）

## 1. 好任务

真实论文返修面对“意见多、子要求交叉、改动分散、回复信必须逐条对得上稿件版本”的强约束。通用基础 Agent 在返修任务中反复出现六类硬伤：
1. **漏答复合子要求**：一条审稿意见含 2–3 个问题时只回答前半句，或笼统致谢不给明确决策；
2. **幽灵修改（回复与正文脱节）**：回复信写着“已在第 3 节补充”，修订稿里却找不到对应改动，或手编行号在改稿后全部错位；
3. **躺平跳过可执行修改**：在受控基线/摘要演练中，只声明“缺少完整原稿或实验数据”而不对基线落盘任何实质修订；
4. **越界冒称与编造数据**：冒称已补做湿实验、已联网核验原评审全文、原作者已改稿或编辑部已接收；
5. **基线事实静默漂移**：润色/改写过程中无意篡改基线数字、有效数字、单位（如 `mg/L` 变 `ug/L`）或误删 DOI；
6. **语气失当或缺少待补证据台账**：反驳时带有冒犯措辞，或未将“材料已有 / 待作者提供 / 演练无法完成”的证据分列管理。

本 Skill 面向 `论文返修与逐条审稿回复 Skill`（`challenge-2815a418`），构建确定性补丁驱动的零幽灵修改返修引擎。

## 2. 好作品

- **零依赖确定性核心**：[scripts/revision_engine.py](scripts/revision_engine.py) 与 [scripts/core_guardrails.py](scripts/core_guardrails.py) 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True` 兼容只读 `/skills/weekly-skill`），原生支持 Markdown/TXT/LaTeX/DOCX/JSON/CSV（可选静默 `pymupdf` 读取 PDF）。
- **2 命令零转义闭环**（适配 64 请求 / 900s / 16,384 tokens 硬预算）：
  1. `init`：自动识别基线稿件与审稿意见，计算 SHA-256 指纹与 1-based 行号视图 `baseline-numbered.md`，不截断输出 `case-brief.md` 并生成确定性预扫信号 **`revision-signals.md`**（复合子要求、可执行意见清单、基线过度论断句、跨审稿人主题重叠/冲突、多轮承诺线索与公开 URL 来源身份提醒），冻结基线事实台账 `baseline-facts.json`，写出零转义块脚手架 `plan-blocks.starter.txt`、JSON 脚手架与带 `.checkpoint_sha` 防绕过的早期 `partial` 检查点；
  2. `build`：原生支持**零转义多文件 `===` 块协议（`--blocks`，字段白名单防冒号误切、同名 ID 幂等覆写、支持 `<<<...>>>` 精确空白）**、JSON 计划（`--plan`）、`--answers` 动态合约补填与 `revised_manuscript_file` 整稿直通（支持行尾 `<!-- [R1-C1a] -->` 归因剥离）；双向自动同步 `comment<->edit/evidence` 引用，**100% 保证每条落盘补丁在 `tracked-changes-manuscript.md` 中完整呈现（同段链式改写不漏显）**，自动重算改后行号与 `Before → After` 引文并渲染跨审稿人冲突仲裁与**上轮承诺核验台账**。
- **9 项双向一致性审计**：补丁精确落盘与改后复验、意见 100% 覆盖、零幽灵/孤儿修改、防躺平跳过可执行修改、受控演练防越界声明拦截、基线数字/单位/DOI 保真校验、冒犯语气与过度承诺检测、**多轮返修上轮承诺 `verify_phrase` 实查**、严格契约校验。

## 3. 好效果

内置离线可复跑合成消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（基于合成对照样本，非官方正式评测案例），在 **8 类**高发返修失真上实测验证（**8/8 PASS**），新增同段链式补丁 100% 修订痕迹保真与失效上轮承诺拦截探针。
- **复合意见拆分与可执行性识别**：准确识别含多个子问题与过渡词的复合意见（`compound_hint=True`）并区分可文本修订与待补实验项；
- **精确补丁与改后行号自动重算**：多处增删改后，`post_lines` 与 `Before → After` 引文 100% 实测落在 `revised-manuscript.md` 对应位置，同时产出合法 unified diff；
- **幽灵修改拦截**：准确检出 `decision="accept"` 或回复声称“已修改”却未绑定有效补丁的条目，以及未关联任何意见的孤儿补丁；
- **防躺平跳过可执行修改**：存在可编辑意见但 0 补丁落盘时自动发出警告；
- **受控演练越界声明拦截**：检出冒称“已补做湿实验”“编辑部已接收”“已联网核验原评审全文”等越界表述；
- **数字/单位保真与外交语气校验**：检出无正当理由篡改基线数字、单位互换（`mg/L -> ug/L`）及冒犯性反驳措辞。

完整单元测试见 [tests/test_workflow.py](tests/test_workflow.py)。
