# Citation Integrity v3.1 — 学术参考文献与引用管理 Skill

面向科研写作与论文修改场景的 Agent Skill，聚焦学术引用管理最易出错的四个核心环节：**挂得对（论断级定位）、编得顺（原子重编号与跨区同步）、收得净（多源/双语/预印本可解释去重）、对得上（原文与元数据真实性核验）**。

## 核心能力与相对基础 Agent 的实质增益

| 能力模块 | 核心功能 | 解决的痛点 |
|---|---|---|
| **全景基线审计 (`audit`)** | 支持 MD/TXT/HTML/TeX/DOCX（含表格、脚注、尾注、Word/Zotero 域与无括号上标检测）；自动识别 BibTeX（含 `@string` 宏与 `#` 拼接）、RIS、EndNote (`.enw`/`.xml`)、CNKI RefWorks、NoteExpress、PubMed NBIB、CSL-JSON、CSV/TSV、纯文本文献表；无外部库时也自动对稿件自带文末表去重与著者—出版年闭环校验 | 消除基础 Agent 漏读 CNKI/NBIB/DOCX 脚注、漏检稿件自带重复条目、段末堆引与无引量化论断的问题 |
| **本地/在线证据核验 (`evidence`)** | 批量提取 PDF（自动调用 PyMuPDF/pypdf/pdfplumber/pdftotext，无依赖时安全回退）、DOCX、TXT、MD 及文献库摘要，**离线交叉比对本地原文首页元数据（年份/DOI/第一作者）**，为每处引文召回最相关段落与页/行号并标注数值差异；可选 `--online` 按 Crossref → arXiv → OpenAlex 三通道核验 DOI/撤稿/正式版（断网优雅降级） | 即便完全离线也能检出错误年份/错贴 DOI；大幅压缩逐篇人工翻查成本，拦截仅看标题臆断 `supported` |
| **多信号可解释去重 (`dedup`)** | 覆盖同 DOI/arXiv/PMID、中英文双语重复（同 DOI 或同年+同卷+同首页+中文姓氏拼音）、预印本与正式版、会议与期刊扩展版；内置同名/同姓不同名防误并与团簇校验；输出无损规范合并库、`dedup_report.json` 与 `key_map` | 杜绝误并同名作者不同论文；合并正式版时完整保留预印本 DOI、arXiv ID 与双语译名 |
| **出版级格式转换 (`format-refs`)** | 确定性转换并渲染 **GB/T 7714—2015（顺序编码与著者—出版年，含 `[J]/[M]//[C]//[D]/[P]/[S]/[EB/OL]`）**、**APA 7th（含字母序与 `2020a/b` 消歧）**、**IEEE**、**Vancouver** 及全字段无损 **BibTeX / RIS / EndNote / CSL-JSON**；支持 `--markup markdown\|plain\|html` 与 `--order-from` 同步稿件首现顺序 | 消除手写 GB/T 7714 英文作者大小写、中文“等”/英文“et al.”、`[C]//` 与标点错误，绝不编造缺失字段 |
| **正文+文末体例互转 (`convert-style`)** | 原子同步转换整篇稿件的**正文引文与文末列表**：支持顺序编码 (`[1]`) ↔ 著者—出版年 (`apa7`/`gbt7714-ay`，自动 `2020a/b` 消歧与字母序重排) 及键引用 (`[@key]`/`\cite{key}`) → 目标规范成品，歧义条目保留原貌并明确记录 | 将全篇数十处体例互转从易漏改的多轮手工操作压缩为一次零错原子操作 |
| **原子双向重编号 (`renumber`)** | 一次性同步更新正文、表格、图表注、脚注、附录及文末列表，保留 `[1]`/`［1］`/`【1】`/`<sup>[1]</sup>`/`^[1]^`/`$^{[1]}$` 原样式；支持 `--merge-label 3=2` 合并去重、LaTeX `--key-merge` 与 `\bibitem` 重排，以及**原生 XML 保样式 DOCX 重编号（跨拆分 Run 安全，可选 `--bare-superscript`）** | 彻底消除顺序替换连锁错号、遗漏附录/表注与破坏 Word 排版样式的问题 |
| **回绑终审与契约校验 (`audit --citation-map` / `contract-check`)** | 拦截错换合法 `source_id`（张冠李戴）、同行重复漏映射、`metadata_only` 冒充 `supported`；严格校验 Bohrium `--harness-contract`、精确 `case_id`、严格 JSON 与非空交付路径 | 确保每一处引用都能从成品可验证地回溯至原稿、文献库与原文依据 |

## 环境要求与目录结构

- **运行依赖：** Python 3.9+ 标准库即可运行全部核心命令，**无需安装任何第三方 pip 包**。处理本地 PDF 时若环境已安装 `pymupdf`、`pypdf`、`pdfplumber` 或 `pdftotext` 会自动加速，未安装时自动回退并标明提取器。
- **目录结构：**
  - `SKILL.md`：Agent 主触发与五步执行手册
  - `scripts/citation_manager.py` + `scripts/citlib/`：模块化零依赖 CLI 与核心引擎
  - `references/`：`methods.md`（判定规则）、`style-guide-matrix.md`（跨格式映射与国标/APA细则）、`task-quality-gates.md`（交付质量门）、`failure-modes.md`（常见失败模式清单）
  - `assets/`：`citation_map.schema.json`、`dedup_report.schema.json`、`changes.schema.json`
  - `examples/`：完整可运行的双语合成演示（含原稿、BibTeX、CNKI 导出与本地原文摘录）
  - `tests/`：自动化回归测试集

## 最小调用示例（合成示例，非正式测评案例）

进入本 Skill 目录执行以下命令（输出到临时目录 `/tmp/ci_demo`，不修改 `examples/` 原始输入）：

```bash
# 1. 基线审计（自动识别 BibTeX @string 宏 + CNKI RefWorks 导出，检测乱序、段末堆引与重复候选）
python3 scripts/citation_manager.py audit \
  --manuscript examples/manuscript_draft.md \
  --library examples/library_en.bib \
  --library examples/library_cnki.txt \
  --output /tmp/ci_demo/audit_before.json --force

# 2. 检索本地原文证据并交叉核查论断中的数值
python3 scripts/citation_manager.py evidence \
  --manuscript examples/manuscript_draft.md \
  --library examples/library_en.bib \
  --library examples/library_cnki.txt \
  --sources examples/sources \
  --output /tmp/ci_demo/evidence_brief.json --force

# 3. 合并已核实的预印本（r0002）与双语 CNKI 重复条目（r0004）至正式版（r0001），输出规范库与去重报告
python3 scripts/citation_manager.py dedup \
  --library examples/library_en.bib \
  --library examples/library_cnki.txt \
  --merge r0002=r0001 \
  --merge r0004=r0001 \
  --prefer-lang zh \
  --output-library /tmp/ci_demo/references_clean.bib \
  --format bibtex \
  --report /tmp/ci_demo/dedup_report.json --force

# 4. 转换为 GB/T 7714-2015 文献表并检查缺失字段
python3 scripts/citation_manager.py format-refs \
  --library /tmp/ci_demo/references_clean.bib \
  --style gbt7714 \
  --output /tmp/ci_demo/references_gbt7714.md \
  --report /tmp/ci_demo/format_missing.json --force

# 5. 原子重排稿件并同步合并文末重复条目 [4]->[1]、[2]->[1]
python3 scripts/citation_manager.py renumber \
  --manuscript examples/manuscript_draft.md \
  --output /tmp/ci_demo/manuscript_renumbered.md \
  --mapping /tmp/ci_demo/number_map.json \
  --merge-label 4=1 \
  --merge-label 2=1 \
  --uncited error --force

# 6. 可选：将顺序编码稿件一键转换为 APA 7th 著者—出版年制（正文与文末同步）
python3 scripts/citation_manager.py convert-style \
  --manuscript /tmp/ci_demo/manuscript_renumbered.md \
  --library /tmp/ci_demo/references_clean.bib \
  --to apa7 \
  --output /tmp/ci_demo/manuscript_apa7.md \
  --report /tmp/ci_demo/style_map.json --force
```

完整演示说明与预期现象见 [examples/expected_demo_notes.md](examples/expected_demo_notes.md)。

## 适用范围、限制与维护验证

- **适用范围：** 真实学术稿件（Markdown/TXT/HTML/LaTeX/DOCX）与多源文献库的引用定位、去重、格式转换、原子重编号与论断核验。
- **已知限制：** 扫描版 PDF 需配合 OCR 工具；含动态 Zotero/EndNote/Word `CITATION` 域代码的 DOCX 会显式拦截以免损坏域，需在 Word/插件中同步；在线核验依赖网络访问，断网时自动记录 `unresolved` 并回退本地核验。
- **维护测试：** 在 Skill 根目录运行：

```bash
python3 -B -m unittest discover -s tests -v
```
