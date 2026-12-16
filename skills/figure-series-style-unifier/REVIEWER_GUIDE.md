# 系列图素材与风格统一复核指南

先按 [README](README.md) 构建示例。以下相对路径从示例目录算起。

检查 `output/sequence.svg`、`output/sequence.png` 和联系图。执行 `python3 -B output/verify_series_style.py output` 核对交付摘要。

若使用图像模型，另按实际输入登记 `image_requests`，核对模型输出与原始要求。位图摘要只能证明当前文件与复核记录一致，不能独立判断科学内容是否正确。

## 复核异常情况

在示例中检查左、右两个圆是否来自同一份素材。任意改变已验收 PNG 的一个像素后，独立验收应报告文件变化。
