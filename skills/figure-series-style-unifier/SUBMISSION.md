# 系列图素材与风格统一（`figure-series-style-unifier` v2.3.0）

## 好任务

- **适用对象与场景**：面向论文与科研汇报中的多图系列插图（G01），解决同类对象画法不一、色板与字体漂移、图标重复绘制、术语不统一，以及增补或替换单图时难以延续既有视觉规范的问题。
- **典型输入与期望产出**：输入为 `/input/case.json`、`task.md`、已有或待增补的 SVG/位图系列图稿、参考样式（`style.json`）、素材清单（`assets_map.json` 与 SVG/PNG/JPEG 图标）及可选术语表（`terms.csv`）；期望产出为风格统一后的系列图稿（保留原生可编辑 SVG 与自动 PNG 预览，或锚点锁定的位图成图）、可继续复用的样式/素材配置（`unified-style-config.json`、`assets-mapping.json`、`series-style-guide.md`、`series-manifest.json`）及对齐 `output_contract` 的 `result.json`。
- **明确边界**：聚焦既有科学内容的视觉统一与素材/规则复用，不自行臆造科学结论或数据；不自动重绘复杂自由分支拓扑图；无宿主生图工具时如实记录 `partial` 与待补图清单，不以原图或预览图冒充新生成图稿。

## 好作品

- **模块分工**：
  - `SKILL.md`：三步执行入口（`init` 盘点画像 → Track A 矢量统一 / Track B 锚点锁定生图 → 非阻断 `build` + `verify` 四维终检），明确 64 请求 / 900 秒预算护栏与科学零篡改红线。
  - `scripts/series_style_engine.py`：核心双轨引擎。`init` 自动画像每张 SVG 的色板、`off_palette`、字体、字号、线宽、圆角、图标槽位（`rect`/`image`/`circle`/`ellipse`/无文字 `<g>`），提取嵌套 `style.json`（`typography`/`geometry`/`palette`）、解析 `assets_map` 路径与 `terms.csv`，并自动生成 `/app/work/corpus-digest.md`、`/app/work/series-spec.starter.json` 与 `/app/work/series-prompt-pack.md`；`build` 执行 ID/CSS 作用域隔离绑定、颜色/字体/字号/线宽/圆角/术语统一、科学数值与单位/符号/拓扑不变量校验、跨图一致性与文本出界审计、带前景主色块与底色标注的 `series_contact_sheet.png` 生成，以及默认非阻断落盘。
  - `scripts/artwork_checks.py`、`scripts/series_delivery.py`、`scripts/new_panel.py`、`scripts/core_guardrails.py`：分别负责 SVG 引用/作用域隔离与外部篡改检测、可选圆角/边缘标签微调与多目录契约镜像及位图复核清单、显式线性面板组合渲染，以及严格 JSON/契约适配与断点防绕过护栏。
  - `references/domain-rules.md` 与 `assets/series-spec-template.json`：提供生图风格锁提示词模板、位图自检规则与标准规格样例。
- **复用方式**：新案例或后续增补/替换单图时，直接沿用产出的 `unified-style-config.json`、`assets-mapping.json`、`series-style-guide.md` 与 `/app/work/series-prompt-pack.md`，按同一 `style_tokens`、`color_remapping`、`term_replacements` 与 `asset_bindings` 增量构建并运行 `verify_series_style.py /app/output --input-dir /input` 核验。

## 好效果

- **本地实际验证**：
  - 全量离线单元测试套件（含完整性、回归、SVG 作用域与位图槽位、契约对齐、多轮重复构建防旧图混过、嵌套 `style.json` 与相对素材路径、文本出界告警与纯位图源哈希校验）全部通过，零报错、零跳过。
  - 独立离线演示 `python3 -B examples/run_demo.py ../demo-05` 端到端跑通 `init → build → verify_series_style.py`，产出可编辑 `sequence.svg`、`sequence.png`、带色块联图与完整哈希清单。
  - 通过 `preflight_skill.py` 全部静态门禁、纯文本白名单、CLI `--help` 冒烟与全量单测检查。
- **已知限制**：
  - 离线单测与演示均基于合成样例，不能直接等同于平台评测得分。
  - 矢量渲染若环境缺少 `resvg-py`/`rsvg-convert`/`CairoSVG` 而回退到 `PyMuPDF`，带复杂渐变/遮罩/箭头的 SVG 预览仍需结合原图目视复核。
  - 位图成图的科学语义正确性无法仅靠像素/哈希检查证明，必须通过 `series_contact_sheet.png` 与原尺寸图完成人工/多模态目视复核。
