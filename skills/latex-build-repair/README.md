# LaTeX build and repair

采用工程预检和结构化变更记录，保留原版的干净重编、成品哈希和编译入口核对。预检列出根文件、文献后端和工具可用性。

运行流程和支持的入参见 [SKILL.md](SKILL.md)。本地用例使用合成数据，可从本目录运行：

```sh
python3 -B -m unittest discover -s tests -v
```
