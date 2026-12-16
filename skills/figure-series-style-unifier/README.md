# 系列图素材与风格统一

版本 2.2.3 · MIT

重复构建时，按 `series-manifest.json` 中的 `generated_figures` 和 `declared_figures` 核对新图与明确沿用的图。漏建的必交图或交付目录里未登记的文件会列在 `work/delivery-gaps.json`，原文件保留。`required_files` 支持路径字符串和带 `path` 的对象。

从参考样式提取色板、字体和图标映射，整理现有 SVG，或指导图像工具按同一套要求绘制新面板。

## 离线示例

在技能根目录运行以下命令。Windows 可用 python 替换 python3。示例会创建外部工作目录，不会更改原始输入。

```bash
python3 -B examples/run_demo.py ../demo-05
python3 -B -m unittest discover -s tests -v
```

用两枚可复用图标组织三个节点，输出可编辑 SVG、PNG 预览和联系图。按工作目录的 panel-readback.json 核对每条边和源素材。这个例子不需要图像服务。

## 本版复核重点

在同一输出目录重新初始化后，先前清单会归档到工作目录，重新构建后才能通过验收。验收命令加 `--input-dir` 可核对已记录的源 SVG、所用图标、面板计划与输入目录内的工单。省略该选项时仅检查交付目录。

复用同一图标时分别检查两个槽位、箭头和颜色。显式登记的新增位图必须经过当前文件的目视复核。文件或解码像素与已登记参考图、自动预览相同时，不能作为新图验收。

Python 3.9+、Pillow。SVG 渲染需 resvg-py、rsvg-convert、CairoSVG 或 PyMuPDF。图像生成由宿主工具提供。

执行流程见 [SKILL.md](SKILL.md)，验收方法见[复核指南](REVIEWER_GUIDE.md)。
