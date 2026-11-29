# 阅读03｜文献翻译

可追溯科研文献翻译 Skill，入口为 SKILL.md，字段和示例见 references/output-format.md。

按 prepare_source.py → Agent 维护术语表并逐句翻译 → audit_translation.py → render_bilingual.py 执行。Python 3.8+ 标准库；PDF 提取需 pdftotext 在 PATH。每轮提取使用新输出目录。审计后若修改任何输入，重新审计后再渲染。

运行 python tests/test_translation.py 可复现文本提取、句级审计、双语渲染及负例检查。自动通过不代表语义认证。

实际题目背景、提交说明和验证记录保存在提交 ZIP 外的同题文件夹。包内无正式案例答案。
