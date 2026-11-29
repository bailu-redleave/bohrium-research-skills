# 文献证据知识图谱

采用来源和段落预检，修复段落计数恒为零的问题。沿用第一轮对 DOI 与来源 ID 冲突的拦截和跨论文边校验。

运行流程和支持的入参见 [SKILL.md](SKILL.md)。本地用例使用合成数据，可从本目录运行：

```sh
python3 -B -m unittest discover -s tests -v
```
