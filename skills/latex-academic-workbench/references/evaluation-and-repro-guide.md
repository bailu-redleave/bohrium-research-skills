# 可复现构建与公平对照复核清单

本清单用于支持独立复核（**结果可核验性**与**复现得了**）以及基础 Agent 与加载本 Skill Agent 之间的公平对比证据留存（**增益可验证性**）。清单项仅可依据真实执行命令与已检查产物勾选，不得凭记忆补填。

## 1. 交付完整性与可编辑性

- [ ] `result.json` 保留精确 `case_id` 与 `output_contract` 声明的全部字段；所有声明的交付路径均位于输出目录内且非空。
- [ ] 交付目录包含完整、纯净的可编辑 `.tex` 主文件、子文件、本地 `.cls`/`.sty`/`.bst`、`.bib` 与图像依赖，不含 `.aux`/`.toc`/`.fls`/`.bcf`/`.run.xml` 等陈旧中间文件。
- [ ] `delivery-verification.json` 校验通过，且声明的源码树与 PDF 哈希与 `build-report.json` 完全一致。
- [ ] 若因环境或材料受限未能产出完整 PDF，已诚实标注 `partial`/`blocked`，保留可继续编辑的源码，并分列说明材料缺失、需人工确认项与运行阻塞证据。

## 2. 科学内容与排版正确性

- [ ] `tex_verify.py` 的 `source_fidelity` 已复核：无意外遗漏的关键实验数字（`missing_from_tex` / `missing_from_pdf`），无未经来源支撑的新增数据（`ungrounded_in_tex`）。
- [ ] 公式对齐、括号伸缩、上下标、变量斜体与算子/单位正体、编号与 `\eqref` 与原文意图一致。
- [ ] 表格列数、合并单元格、三线表样式、数值/单位/表头归属正确，未使用 `\resizebox` 掩盖宽表溢出，且 `\caption` 位于 `\label` 之前。
- [ ] 所有 `\cite` 与 `.bib` 条目一一对应，所有 `\ref`/`\eqref`/`\cref` 与 `\label` 完整解析，无重复标签，未硬编码编号或虚构文献字段。
- [ ] 模板必填元数据（标题、作者、摘要、关键词、章节结构等）已按材料覆盖；缺失元数据已标注为 `source_gaps`。

## 3. 编译收敛与可复现证据

- [ ] 最终交付在纯净源目录上执行了 `tex_build.py --clean`，`status == "success"`，`bibliography_status != "errors_present"`，`cross_reference_status == "clean"`。
- [ ] `build-report.json` 的 `environment_manifest` 已记录：TeX 引擎及完整版本、文档类与全部已加载宏包日期/版本、嵌入字体列表、实际命令序列、轮次及生成态收敛哈希。
- [ ] PDF 后检通过：有效 `%PDF-` 文件头与 `%%EOF`、合理页数、无空白页、无未解析 `??`/`[?]`、无原始 LaTeX 命令泄漏、无非预期未嵌入字体或缺失字符（`Missing character`）。
- [ ] 对首页、含 `>3pt` Overfull 盒页面、关键公式/表格页及参考文献页执行了 PNG 渲染抽查（若无渲染工具，已在 `uncertainties` 如实说明）。
- [ ] 如条件允许，已执行 `--verify-repro` 双干净构建比对，并区分字节级一致（`byte_identical`，可配合 `--deterministic`）与页数/文本一致（`normalized_text_identical`）。

## 4. 公平对照（基础 Agent vs Skill Agent）证据记录规范

仅使用真实运行记录，严禁编造对照基线或提升百分比：

| 对照维度 | 应留存的客观证据 |
|---|---|
| 质量增益 | 相同输入与环境下的最终状态、独立根因修复率、残余编译/引用/表格/数值错误数、PDF 后检与视觉问题数。 |
| 效率增益 | 实际工具调用次数、TeX 编译轮次总数、总耗时（秒），以及静态预检提前拦截并避免无效试错编译的具体报错列表。 |
| 方法边界 | 明确列出静态分析未覆盖的动态 TeX 宏构造、容器缺失的工具/字体及仍需人工复核的条目。 |
