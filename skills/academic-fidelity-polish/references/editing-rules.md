# 最小编辑、文体矩阵与双语保真判定规则

本文件是通道 A（最小语言润色）与通道 B（独立对抗回读）的判定依据。若与用户明确指令、原稿事实底稿、用户术语表或目标期刊指南冲突，以用户材料为准。

---

## 1. 四步最小编辑决策树（通道 A）

对每个 `in_scope: true` 且 `protected: false` 的单元，按顺序判定：

1. **硬错误（Correctness）**：是否存在主谓一致、时态语态、冠词介词、单复数、拼写、标点、搭配或中式直译语法错误？
2. **术语与一致性（Terminology & Consistency）**：是否偏离术语表规范词、存在跨章节连字符/大小写/英美拼写漂移，或违反缩写首现定义规范？
3. **文体与语域（Register & Discourse）**：是否含口语化、缩略形式、宣传化/绝对化措辞、空洞套话，或与目标体裁（期刊/学位论文/基金/审稿回复/摘要）不符？
4. **可读性与句法清晰度（Clarity）**：是否存在悬垂修饰、指代不明、信息焦点错位或影响理解的冗长粘连句？

- 四项全否 → 保持原句（`action: "keep"`），**严禁为“提高改写率”做无意义同义替换**。
- 任一项为是 → 仅改对应位置，并立即进入**通道 B 对抗核验**；若改动损害任一受保护事实或论断强度，则撤回或重构改法。

---

## 2. 四级论断强度阶梯与语义边界（通道 B 核心）

润色严禁替作者升格或降格科学主张。跨级替换一律视为保真失败：

| 强度层级 | 英文代表表达 | 中文代表表达 | 保真红线 |
| --- | --- | --- | --- |
| **Tier 4 · 确证级** | `prove`, `establish`, `confirm`, `demonstrate`, `conclusively`, `definitively` | 证明、证实、确证、验证、必然 | 仅原文已明确使用且任务不要求科学审校时保留；严禁由低级词升格而来 |
| **Tier 3 · 实证级** | `show`, `reveal`, `indicate`, `observe`, `exhibit`（不含图注引介 `as shown in Fig.`） | 表明、显示、揭示、发现、表现出 | 不得随意升格为 `prove`/`demonstrate`，也不得降格为 `speculate` |
| **Tier 2 · 审慎提示级** | `suggest`, `imply`, `appear to`, `seem to`, `preliminarily`, `consistent with` | 提示、初步表明、初步显示、暗示、似乎、与……一致 | 不得为“语言有力”删去“初步”或改为“证明” |
| **Tier 1 · 推测/情态级** | `may`, `might`, `could`, `potentially`, `likely`, `probably`, `hypothesize`, `promising` | 可能、或许、有望、推测、假设、潜在 | 不得为简洁删除情态词把推测变成确定事实 |

### 其他硬性语义边界

- **因果 vs 关联**：`associate with` / `correlate with` / `predict`（相关/关联/预测）≠ `cause` / `drive` / `induce` / `mediate` / `lead to`（导致/驱动/诱导/介导）。
- **否定与无显著差异**：`no significant difference was detected`（未观察到显著差异）≠ `the two groups were equivalent`（两组等价）；否定词（`not`/`no`/`without`/`fail to`/`未`/`无`/`并非`）的作用域不可跨越主语或从句漂移。
- **限定与适用范围**：`only`、`mainly`、`partially`、`in vitro`、`in this cohort`、`under the tested conditions`（仅/主要/部分/在体外/在本研究条件下）不可删减或泛化为普适结论。
- **显式比较与端点**：`≤ 8 ms`、`p < 0.05`、`≥ 90%`、`at least`、`no more than` 的方向与是否含端点（`<` vs `≤`）严禁变化；允许纯排版等价统一（`<=` → `≤`，`10-20` → `10–20`）。
- **语法形态 vs 论断变化**：`The results suggests` → `The results suggest` 属纯主谓一致语法修正，未改变 Tier 2 强度，在 `reason` 中明确写明。

---

## 3. 五大学术体裁语域矩阵

| 目标体裁 | 对应配置键 | 人称与自称 | 时态与语气要点 | 典型禁区 |
| --- | --- | --- | --- | --- |
| **期刊论文（英文/中文）** | `journal_en` / `journal_zh` | 英文依原文/期刊保留 `we` 或客观主语；中文优先沿用“本文/本研究” | **Abstract/Methods/Results** 叙述本次实验与观测多用一般过去时；**Introduction** 已知事实与 **图/表陈述** 用一般现在时；**Discussion** 解释与外推结合过去时/现在时及情态限定 | 缩略词（`don't`）、口语词（`a lot of`）、宣传词（`revolutionary`/`突破性`）、全篇统一改被动或全改主动 |
| **学位论文** | `thesis_zh` / `thesis_en` | 中文常用“本文/本章”；英文遵循学校指南 | 强调跨章节术语、图表编号与符号一致，章节过渡清晰，完整保留实验边界、阴性结果与局限性 | 跨章同概念异名、口语化叙述、删减方法前提 |
| **基金申请书（NSFC/NIH）** | `grant_zh` / `grant_en` | 中文保持“本项目/申请人/项目组”；英文区隔前期基础与拟开展研究 | 前期工作用过去/现在完成时，拟开展内容用“拟采用/预期”或 `will investigate` / `aims to evaluate`，逻辑紧扣“科学问题—假说—路线—可行性” | 把“拟研究”改写成“已完成”口吻；加入“必将彻底解决”“世界首创”等无依据承诺 |
| **审稿回复（Rebuttal）** | `rebuttal` | 第一人称复数 `We thank the reviewer...` | 礼貌、建设性、非防御性；逐条清晰区分“已按意见修改（附确切章节/页行/图表位置）”与“基于证据的礼貌澄清” | 情绪化或指责性语气；篡改审稿人原话（审稿人引用块应保持 `keep`） |
| **英文摘要（Abstract）** | `abstract_en` | 精炼客观，沿用原文人称 | 独立自洽（按期刊要求在摘要内首次出现即定义复用缩写）；紧扣 Background→Gap→Method→Quantitative Result→Hedged Implication；严格遵守字数上限 | 开篇空话（`With the rapid development of...`）；为凑字数删掉样本量、统计界限或限定词 |

---

## 4. 中式英语与直译腔重构指南

润色中译英稿件或直译腔英文时，**必须真正消除直译腔与冗余结构**，同时通过通道 B 回译确认语义零偏移：

| 问题类型 | 典型直译腔 / 冗余原句 | 保真学术改写 | 改动原理 |
| --- | --- | --- | --- |
| **主题优先→主语优先重构** | `With the rapid development of AI, medical imaging analysis has attracted more and more attention.` | `Advances in artificial intelligence have substantially expanded interest in medical image analysis.`（或视上下文删去套话直接切入研究缺口） | 去除中式套话 `With the rapid development of` 与口语 `more and more`，以真实信息重心作主语 |
| **冗余名词化压缩** | `We conducted an investigation into the effect and made an analysis of 30 samples.` | `We investigated the effect and analyzed 30 samples.` | 动词化 `conduct an investigation into` → `investigate`，保留施事 `We` 与数值 `30` |
| **无主语中文误补 `we`** | 中文原句：“实验结果表明该方法误差低于 2%。”（若无明确施事） | `Experimental results indicate that the method achieves an error below 2%.` | 不盲目添加 `We found that`，保留客观信息焦点与 `below 2%` |
| **悬垂分词修复** | `Using finite element analysis, the peak stress decreased by 12%.` | `Finite element analysis showed that peak stress decreased by 12%.`（或 `Using finite element analysis, we observed a 12% decrease in peak stress.`） | `peak stress` 不能充当 `Using` 的逻辑主语；修复后保留 `12%` 与下降方向 |
| **英文搭配与冗余修正** | `We discussed about the reason is because of noise, despite of filtering.` | `We discussed whether this discrepancy stemmed from noise despite filtering.` | 修正 `discuss about`、`the reason is because`、`despite of` 等高频硬错 |
| **中文空洞套话压缩** | `本文对算法进行了深入的研究，并取得了良好的效果。` | `本文研究了该算法的性能，在测试集上观察到精度提升。`（**注**：仅当原文另有依据时才具体化；若原文未给具体指标，不得编造，仅压缩空洞结构并标注 `needs_human_review`） | 删去“进行了……的研究”空壳，绝不无中生有添指标 |
| **逻辑连接词克制** | 原句无因果却硬加 `Therefore` / `因此` | 删去无依据连接词，或改用符合真实关系的衔接（如并列/递进） | 连接词服务真实逻辑，不制造伪因果或伪转折 |

---

## 5. 术语、缩写与双语对齐规则

1. **术语表优先级高于通用偏好**：用户术语表规定的 `canonical` / `canonical_zh`、连字符与大小写须全篇执行；若术语表内部冲突（同一别名指向多个规范词或同一缩写对应多个全称），停止强制替换并在 `uncertainty` 中标记 `needs_human_review`。
2. **首次出现定义规范**：
   - 英文稿件：`full form (ABBR)`，如 `machine learning (ML)`；句首允许首字母大写 `Machine learning (ML)`；
   - 中文稿件：`中文全称（English full form, ABBR）` 或 `中文全称（ABBR）`，依目标期刊统一；
   - 摘要与正文是否各自首次定义依期刊风格（可传 `--section-abbreviation-check` 核验）；
   - **严禁猜测未知缩写全称**；全文未给出全称时保留原缩写并在 `uncertainty` 中请作者确认。
3. **双语对照与回译校验**：明确要求中英双语对照或中译英润色时，逐句保留来源映射；数字、复合单位（如 `2 小时` ↔ `2 h`）、显式比较符、公式与引用编号不得改动或重排；对含情态词、否定词、比较级、条件从句的句子执行通道 B 回译复核，并可在补丁的 `back_translation` 字段记录核对要点。

---

## 6. 可核验修改理由（`reason`）编写标准

每条 `action: "edit"` 的 `reason` 必须同时包含 **具体位置/片段 + 问题类别 + 修改依据**，使第三方无需猜测即可判断该处是否该改：

- **合格示例**：
  - `主语 results 为复数，将 suggests 改为 suggest；情态词 may 后接动词原形，将 indicates 改为 indicate（纯语法修正，未改变 Tier 2/Tier 1 论断强度）。`
  - `依据用户术语表，将 machine-learning model 统一为 machine learning model，与第 1 节及全文保持一致。`
  - `原句悬垂分词 Using method X 逻辑主语错位指向 accuracy；改为以 Method X 作主语消除歧义，保留 15% 增幅与 [7]。`
  - `去除直译腔套话 With the rapid development of 与口语 more and more，重组主语聚焦核心对象，未增删事实。`
- **不合格示例（禁止出现）**：`优化表达`、`更地道`、`提升学术性`、`更符合 SCI 风格`、`使句子更流畅`。遇到此类空泛理由必须重写为可核验依据或撤回修改。
