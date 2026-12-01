# 参考文献格式规范与跨库字段映射矩阵

本表沉淀了学术写作中高频文献库格式（BibTeX / RIS / EndNote / CNKI RefWorks / NoteExpress / PubMed NBIB / CSL-JSON）与目标出版规范（GB/T 7714—2015、APA 7th、IEEE、Vancouver）之间的标准字段映射与排版细则，供 Agent 与人工校对复用。

## 1. 跨格式核心字段映射表

| 语义字段 | BibTeX / BibLaTeX | RIS | EndNote (`.enw`) | CNKI RefWorks | PubMed NBIB | CSL-JSON |
|---|---|---|---|---|---|---|
| 文献类型 | `@article`/`@inproceedings`/`@book`/`@phdthesis` | `TY` (`JOUR`/`CONF`/`BOOK`/`THES`) | `%0` | `RT` | `PT` | `type` |
| 作者 | `author` (`and` 分隔) | `AU` / `A1`（逐行） | `%A`（逐行） | `A1`（`;` 分隔） | `FAU` / `AU` | `author[]` (`family`/`given`/`literal`) |
| 题名 | `title` | `TI` / `T1` | `%T` | `T1` | `TI` | `title` |
| 期刊/会议/书名 | `journal` / `journaltitle` / `booktitle` | `JF` / `JO` / `T2` | `%J` / `%B` | `JF` / `T2` | `JT` / `TA` | `container-title` |
| 出版年 | `year` / `date` | `PY` / `Y1` / `DA` | `%D` | `YR` | `DP` | `issued.date-parts` |
| 卷 | `volume` | `VL` | `%V` | `VO` | `VI` | `volume` |
| 期 | `number` / `issue` | `IS` | `%N` | `IS` | `IP` | `issue` |
| 起止页码 | `pages` | `SP` + `EP` | `%P` | `OP` | `PG` | `page` |
| 出版者/学位单位 | `publisher` / `school` / `institution` | `PB` | `%I` | `PB` | — | `publisher` |
| 出版地 | `address` / `location` | `CY` | `%C` | `PP` | `PL` | `publisher-place` |
| DOI | `doi` | `DO` | `%R` | `DO` | `LID` / `AID` `[doi]` | `DOI` |
| arXiv / PMID | `eprint` + `archiveprefix` / `pmid` | `M3` / `N1` / `AN` | `%Z` | — | `PMID` / `PMC` | `PMID` / `URL` |
| ISSN / ISBN | `issn` / `isbn` | `SN` | `%@` | `SN` | `IS` | `ISSN` / `ISBN` |
| URL | `url` | `UR` | `%U` | `LK` | — | `URL` |
| 摘要 | `abstract` | `AB` / `N2` | `%X` | `AB` | `AB` | `abstract` |

## 2. GB/T 7714—2015 核心细则（中英文混排最易错点）

1. **标点符号（高频扣分点）：** GB/T 7714—2015 规定中英文条目**统一使用半角标点符号，并在标点后留一个半角空格**（如 `. `、`, `、`: `），除非具体期刊或案例明示中文条目改用全角标点。
2. **作者著录：**
   - **3 人及以下全部著录**；超过 3 人仅列前 3 人，中文文献后加 `, 等.`，英文文献后加 `, et al.`。
   - **英文作者格式：** 姓前名后，**姓全大写，名取大写首字母且不加缩写点**（如 `VASWANI A, SHAZEER N, PARMAR N, et al.`）。
   - **中文作者格式：** 保留中文全名（如 `张三, 李四, 王五, 等.`）；团体作者保留全称，不拆分。
3. **文献类型与载体标识：**
   - 期刊文章：`[J]`（纯电子期刊无卷页码可用 `[J/OL]`）
   - 专著/图书：`[M]` — `作者. 书名[M]. 出版地: 出版者, 出版年: 页码.`
   - 会议录析出论文：`[C]//` — `作者. 题名[C]//编者. 会议录题名. 出版地: 出版者, 出版年: 起止页码.`
   - 学位论文：`[D]` — `作者. 题名[D]. 保存地: 保存单位, 年.`
   - 科技报告：`[R]`；标准：`[S]`；专利：`[P]`；电子资源/预印本：`[EB/OL]`。
4. **期刊卷期页：** `期刊名, 年, 卷(期): 起止页码.`；缺卷时写 `期刊名, 年(期): 页码.`；缺期时写 `期刊名, 年, 卷: 页码.`；**严禁出现空括号 `()` 或凭空补页码**。
5. **正文标注形式：**
   - 顺序编码制：上标 `[1]`、`[1-3]`、`[1,3]`，通常置于句末标点前（引文作为句子主语/宾语时与正文平齐，如“参见文献[1]”）。
   - 著者—出版年制：中文 `(张三等, 2023)`，英文 `(Smith et al., 2023)`；同年同作者以 `2023a`、`2023b` 区分。

## 3. APA 7th Edition 核心细则

1. **作者：** `Surname, F. M.`；2–20 位作者全部列出并在最后一位前用 `, & `；21 位及以上列前 19 位 + `, ... ` + 最后一位。
2. **排序与消歧：** 文末按第一作者姓氏字母顺序排（同年同作者按题名字母顺序依次标 `2020a`、`2020b`）；无年份写 `(n.d.)`。
3. **正文引文：** 3 位及以上作者**自首次引用起**即简写为 `et al.`；括号式用 `&`（`(Smith & Doe, 2020)`），叙述式用 `and`（`Smith and Doe (2020)`）。
4. **斜体与 DOI：** 期刊名与卷号斜体（`*Journal Name*, *45*(2), 123–130.`），期号与页码不斜体；DOI 统一写为 `https://doi.org/10.xxxx/...` 且**末尾不加句号**。

## 4. IEEE 与 Vancouver 速查

- **IEEE（顺序编码制）：** `[1] F. M. Author, "Article title," *Journal Abbrev.*, vol. 12, no. 3, pp. 45–52, 2023, doi: 10.xxxx/....`（注意逗号在英文引号内；7 位及以上作者缩写为第一作者 + `et al.`）。
- **Vancouver（顺序编码制）：** `1. Surname FM, Surname FM, et al. Article title. Journal Abbrev. 2023;12(3):45-52. doi:10.xxxx/...`（超过 6 位作者列前 6 位加 `, et al.`）。
