# 科研绘图·系列图的素材与风格统一（v2.1）

## 好任务

论文与科研汇报中的系列插图常出现同类对象画法各异、色板与字体割裂、术语写法不一，以及新增或替换单张图时难以沿用既有规范的问题。本 Skill 面向“同一系列科研图稿的素材复用、风格统一与增量沿用”，覆盖可编辑 SVG 矢量图与平台生图模型位图两类场景，在完整保留科学内容、对象数量、箭头方向与数值单位的前提下，交付风格一致的系列成图与可继续复用的样式/素材配置文件。不自行捏造科学内容，也不将单一审美当作唯一标准。

## 好作品

采用 `init → 选轨统一 → build + 联图目视复核` 闭环架构（入口 [SKILL.md](SKILL.md)，详尽规则见 [references/domain-rules.md](references/domain-rules.md)）：
1. **自动画像与偏差诊断（`init`）**：扫描全部输入 SVG、位图、`style.json`、`assets_map.json`、`terms.csv` 与 `environment/resources.yaml`，自动提取每张 SVG 的 `viewBox`、色板、偏差色值 `off_palette`、字体、线宽与图标槽位（含自动测框的 `<g>`/`circle`），提取每张输入位图的尺寸、宽高比、边缘底色与主色板，并自动预填 `terms.csv`。
2. **双轨统一引擎（`scripts/series_style_engine.py`）**：
   - **SVG 轨**：支持 `#rgb`/`#rrggbb`/`rgb()`/CSS 颜色名统一、整词术语替换、带 ID 与 `<style>` 类名隔离的素材槽位绑定（支持 `rect`/`image`/`circle`/`ellipse` 与自动测框 `<g>` 占位组）、`<marker>` 感知的多后端 PNG 渲染（含增补/替换 SVG 自动补渲染），以及逐标签数值/单位大小写/比较符/上下标/变换矩阵硬核验。
   - **生图模型轨**：明确锚点首图锁定 + 全素材共同传入协议，提供跨图量化一致性审计（`aspect_ratio_spread`、`max_bg_rgb_delta`、量化调色板余弦相似度）、位图非空/区域墨迹/直箭头检查，并与 SVG 轨共享跨图联审拼版图 `series_contact_sheet.png`。
3. **非阻断交付、契约路径对齐与独立验真（`build` + `verify_series_style.py`）**：输出统一成图、含 `reuse_recipe` 与 `consistency_audit` 的 `unified-style-config.json`、`assets-mapping.json`（并自动对齐 `output_contract` 指定的 JSON 路径）、`validation.json`、`result.json` 与独立复核脚本。

## 好效果

全部验证基于本地合成 SVG 与合成位图离线完成（未接触平台隐藏素材，不编造线上分数）：
- **全量单测**：通过 `tests/` 全部 17 项测试（涵盖 XML/CSS 归一、`#rgb`/`rgb()`/CSS 颜色名映射、含内部 `<style>` 隔离与自动测框的 `<g>`/`rect`/`image` 素材绑定与落位渲染、嵌套变换/数值/单位大小写/上下标/比较符防漂移、位图箭头与跨图一致性审计、`output_contract` 路径自动对齐及 `series_contact_sheet.png` 生成），0 失败、0 跳过。
- **消融对抗**：通过 `benchmarks/run_ablation.py` 全部 6 项反作弊探针（缺风格令牌、缺目标 SVG、缺声明交付图、科学项丢失、空交付拦截、恶意/非法 SVG XML 拦截）。
- **限制说明**：复杂 SVG 滤镜或字体缺失场景仍须目视核对联审图；位图区域墨迹与直箭头检查不替代对曲线箭头与复杂对象身份的人工/视觉模型核查。

## v3.0.0 增量升级说明

- v3.0.0 迭代：新增 `font_size_map` 与矩形 `border_radius` 统一样式、SVG 文本出界风险巡检、自动生成生图锚点提示词包 `/app/work/series-prompt-pack.md`、带主色块与底色标签的联图审核板及可复用 `series-style-guide.md`（18/18 单元测试通过）。
