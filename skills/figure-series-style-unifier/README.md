# Figure Series Style Unifier (`figure-series-style-unifier` v2.0.0)

面向 **G01 科研绘图·系列图的素材与风格统一**（`challenge-c6011c12`）的双轨复用 Skill：同时支持可编辑 SVG 矢量系列图自动化统一与平台生图模型系列图风格锁定、跨面板联审与配置复用。

## 核心能力
- **`init` 自动画像**：解析所有输入 SVG（`viewBox`/色板/字体/槽位 ID/标签）、`style.json`、`assets_map.json`、`terms.csv` 与 `environment/resources.yaml`，自动预填 `term_replacements` 并写早期检查点。
- **`build` 双轨统一与审计**：支持 `#rgb`/`#rrggbb`/`rgb()` 色值与字体/线宽/术语统一、ID 隔离素材绑定、逐标签科学符号/单位/数值/几何防漂移检查、`<marker>` 感知 PNG 渲染、跨面板联审拼版图 `series_contact_sheet.png` 与 `consistency_audit`。
- **可复用交付**：输出统一成图、`unified-style-config.json`、`assets-mapping.json`、`result.json` 与独立复核脚本 `verify_series_style.py`。

## 离线复核
```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
