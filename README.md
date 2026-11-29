# 科研文献研撰 Skills

八个可独立使用的 Agent Skill，覆盖科研写作、PDF 阅读、文献翻译与证据管理。每个目录的 `SKILL.md` 说明适用任务、执行流程、依赖和交付约定。

| 赛题 | Skill | 用途 |
|---|---|---|
| 写作02 学术语言润色 | [academic-fidelity-polish](skills/academic-fidelity-polish/SKILL.md) | 逐句润色、术语与事实保真、改动记录 |
| 写作04 参考文献与引用管理 | [citation-integrity](skills/citation-integrity/SKILL.md) | 引用与条目一致性、文献库去重、编号联动 |
| 写作09 方法与实验章节写作 | [methods-experiment-writer](skills/methods-experiment-writer/SKILL.md) | 实验信息与证据清单、参数核验、可编辑章节 |
| 写作13 LaTeX 写作与编译 | [latex-build-repair](skills/latex-build-repair/SKILL.md) | 可编辑 LaTeX 项目、编译修复与交付校验 |
| 阅读01 文献文档解析 | [literature-document-parser](skills/literature-document-parser/SKILL.md) | 科研 PDF 正文、结构和带来源的引文定位 |
| 阅读03 文献翻译 | [traceable-literature-translation](skills/traceable-literature-translation/SKILL.md) | 按原文单元对齐的双语翻译与保真审计 |
| 阅读14 Nanopublication | [nanopublication-evidence](skills/nanopublication-evidence/SKILL.md) | 科研原子断言与可回查的引文和来源 |
| 阅读15 文献知识图谱构建 | [literature-evidence-graph](skills/literature-evidence-graph/SKILL.md) | 跨论文的实体、关系、段落证据和可复查查询 |

## 使用与复核

1. 将所需的单个 Skill 目录放入 Agent 支持的技能目录，保留脚本和参考资料的相对路径。
2. 按该 Skill 的 `SKILL.md` 检查依赖，提供实际任务、科研材料和所需输出格式。
3. 在交付前运行对应审计，并结合原文复核证据、数字和文档预览。

各目录的 `tests/` 提供合成用例。从仓库根目录运行：

```sh
python -m unittest discover -s skills/citation-integrity/tests -v
```

替换目录名可测试其他 Skill。涉及 PDF、PNG 和 LaTeX 的测试有各自的可选工具，安装方式见对应 Skill 的说明。平台案例由评测环境提供。
