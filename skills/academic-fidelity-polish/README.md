# 学术语言保真润色

保留逐句保真和原稿对齐。修复术语表将已声明缩写同时列作来源别名时的误报，并加入针对性回归。

运行流程和支持的入参见 [SKILL.md](SKILL.md)。本地用例使用合成数据，可从本目录运行：

```sh
python3 -B -m unittest discover -s tests -v
```
