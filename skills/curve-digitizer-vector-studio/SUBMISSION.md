# SUBMISSION — `curve-digitizer-vector-studio` (`v1.2.0`)

## 好任务

本 Skill 面向“S05｜曲线图片的数据恢复与可编辑重绘”（`challenge-c429b75d`）。典型输入为二维折线图或竖棒图 PNG/JPG 图片及配套 `meta.json`（含坐标轴类型、刻度、轴名与各系列名称/颜色）；期望产出为固定表头 `series,x,y` 的 `data.csv`、真正可编辑的纯矢量 `figure.svg`（原生 `<text>` + `<path>`/`<rect>`，零位图嵌入）以及合规 `result.json`。本 Skill 不处理自然照片、概念插画或复杂工程图纸矢量化，并明确界定恢复结果是视觉估读而非丢失原始测量记录。

## 好作品

本 Skill 提供符合题面约定接口 `digitize.py <图片> <meta.json> <输出目录>` 的独立 Python 脚本 `scripts/digitize.py`：
- 自动检测坐标轴边框（支持读取 `meta.json` 显式坐标框或基于暗像素投影定位坐标脊线），支持横轴线性与纵轴线性/对数/高度比例三种标定。
- 基于 RGB/饱和度距离掩码分离多颜色折线与竖棒系列，按列中位数/柱顶位置提取 `(x, y)` 并写出严格表头 `series,x,y` 的 `data.csv`。
- 纯矢量生成器直接输出含 `<g id="axes">`、`<g id="data-series">`、`<g id="legend">` 的可编辑 `figure.svg`（全部标签为原生 `<text>`），同时写出独立核验脚本 `verify_digitize.py` 检查零 `<image>` 嵌入与表头一致性。
- 任何人按 `SKILL.md` 命令即可在新曲线图案例上直接复跑。

## 好效果

我们在本地洁净室完成以下实际验证（不编造平台分数）：
1. **端到端单测**（`tests/test_workflow.py`）：在临时目录动态生成含双色曲线及坐标轴的测试图或元数据样例，验证 `digitize.py` 成功输出 `data.csv`（固定表头 `series,x,y`）、纯矢量 `figure.svg`（含可编辑 `<text>` 与 `<path>`、零 `<image>`）与 `result.json`，且 `verify_digitize.py` 独立通过。
2. **6 探针确定性消融**（`benchmarks/run_ablation.py`）：实测 `6/6` 验证通过（验证线性轴标定精度、对数轴 `log10` 标定精度、高度比例轴标定、竖棒图 `<rect>` 矢量输出、`verify_digitize.py` 拦截 `<image>` 位图套壳、以及拦截错误 CSV 表头）。
3. **14 项预检**（`preflight_skill.py`）：纯文本资源合规、零 `.pyc` 泄漏、`--help` 冒烟与全测试通过。
4. **已知限制**：当两条同色虚/实曲线大面积重叠或被密集图例遮挡时，自动色距分割可能引入局部噪声，需要结合坐标框参数微调或人工复核估读点。
