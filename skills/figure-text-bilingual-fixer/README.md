# 科研图标签与双语排版

版本 2.1.1 · MIT

根据词表纠正拼写、科学符号和中英文标签，保持原图坐标轴、曲线、图例和引线。

## 离线示例

在技能根目录运行以下命令。Windows 可用 python 替换 python3。示例会创建外部工作目录，不会更改原始输入。

```bash
python3 -B examples/run_demo.py ../demo-06
python3 -B -m unittest discover -s tests -v
```

脚本在独立目录中生成一张带拼写错误的曲线图和候选成图。按设计，未签认的标签会列为待处理。查看成图后按复核指南完成验收。

## 本版复核重点

旋转文字的局部边界按实际绘制的可见像素测量。核对原始像素变化量、白底可见变化量和保护区变化量。交付副本或接缝记录变化也会使文件验收失败。

Python 3.9+、Pillow 和可加载的 TrueType 字体。fontTools 用于字形检查。需要生成式修改时使用宿主提供的图像工具。

执行流程见 [SKILL.md](SKILL.md)，验收方法见[复核指南](REVIEWER_GUIDE.md)。
