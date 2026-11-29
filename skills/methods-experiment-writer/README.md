# Evidence-grounded Methods and Experiments Writer

采用第二轮的参数预扫描和 PDF 页摘要，并保留第一轮的 DOCX 段落数字审计与完整证据规则。预扫描先保存阶段文件，列明未扫描的 PDF 数量。

运行流程和支持的入参见 [SKILL.md](SKILL.md)。本地用例使用合成数据，可从本目录运行：

```sh
python3 -B -m unittest discover -s tests -v
```
