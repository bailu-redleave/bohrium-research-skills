# SUBMISSION — 循证学术汇报内容组织引擎（`academic-presentation-architect` v3.0.0）

## 1. 好任务

学术汇报的核心难题不是“生成几页 PPT”，而是“针对指定听众、时长、页数与母版模板，完成有取舍的叙事组织，并让每一页的主张、数字与图表引用都能回到源论文证据”。基础 Agent 常犯五类错误：逐段搬运摘要/Results、页数与时长失衡、讲稿备注直接复制页面要点、忽略真实母版/起始稿、以及缺少追问 Q&A 预案与真实渲染核验。

## 2. 好作品

- **零依赖 OOXML 底座 + 可选 `python-pptx` / LibreOffice 全链路**：[scripts/deck_engine.py](scripts/deck_engine.py) 仅用 Python 3.9+ 标准库即可剖析 `.pptx`/`.potx` 母版、全部 `slideLayout`、起始稿页数/字数/备注/字体与尺寸，输出 16:9 交互式 HTML 预览与完整 CSV/MD/JSON 交付；安装 `python-pptx` 时直接基于真实母版新建或保留原稿改编可编辑 `.pptx`；安装 LibreOffice 时自动渲染真实 PDF/PNG 预览。
- **2 命令零摩擦闭环**：`init`（母版/起始稿体检 + 源材料与图表索引 + 早期 `partial` 检查点）→ `build`（生成/改编 PPTX + 渲染预览 + 8 项确定性审计 + 5 级无损页级证据对齐 + `output_contract` 严格封装）。
- **8 项确定性审计**：主体页数约束、时长配速（`±12%`）、唯一行动标题、听众自适应字数密度、讲稿备注存在性与防复读（Jaccard `> 0.72` 预警）、图表资产存在性、5 级原文短引落地率（`slide-evidence-map.csv`）与 Q&A 预案覆盖。

## 3. 好效果

离线同输入消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（合成样本，非正式评测案例）量化验证 5 项核心能力：
- **纯标准库 OOXML 母版体检**：不依赖 `python-pptx` 准确解析最小合成 `.pptx` 的 `slide_size_in`、母版/版式名称、页数与文本预览；
- **时长与页数约束拦截**：精确捕获页数偏离与总时长超标 `> 12%`；
- **讲稿复读与高密度页拦截**：识别与页面要点 Jaccard `> 0.72` 的复读备注及超过听众字数上限的“文字墙”；
- **5 级页级证据映射**：兼容 JATS 空格并拦截缺失图表引用 `figure_refs`；
- **严格契约与无依赖优雅降级**：无 LibreOffice/`python-pptx` 时诚实写入 `runtime_blocked` 并通过 `additionalProperties: false` 与 `.checkpoint_sha` 校验。
