# 修改记录、术语表与审计合同

## 1. 逐句修改记录

`change-log.jsonl` 使用 UTF-8 编码，每个非空行是一条独立 JSON 对象，不使用 JSON 数组包裹。每个原文单元必须且只能出现一次，并按原文顺序排列。

必需字段：

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `id` | string | 稳定的单元编号，如 `S001`；组记录可使用 `G001` |
| `source_ref` | string | 实际来源定位，如 `source.md / Introduction / P02` 或 PDF 页码与段落 |
| `source` | string | 与该单元完全一致的原文，不得先清洗、规范化或润色 |
| `polished` | string | 该单元在完整改文中的对应文本；未修改时与 `source` 完全相同 |
| `action` | string | `edit` 或 `keep` |
| `categories` | array[string] | 修改类别；未修改为 `["none"]` |
| `reason` | string | 具体、可核验的修改理由；`keep` 可为空字符串 |
| `uncertainty` | string | 待人工确认的问题；没有时为空字符串 |

可增加的字段包括 `terms`、`sources`、`merged_ids`、`notes`、`source_occurrence` 和 `target_occurrence`，但不能替代必需字段。`sources` 只记录实际使用的材料及定位，不写入未读取文献。相同句子在原文或改文中重复出现时，分别用从 1 开始的 `source_occurrence`、`target_occurrence` 指定出现次序，避免定位到前一个同文句。

允许的类别为：`grammar`、`syntax`、`spelling`、`collocation`、`punctuation`、`terminology`、`style`、`concision`、`cohesion`、`formatting`、`translation`、`none`。一条记录可有多个类别，但每类都应在理由中得到说明。

示意记录（虚构示例）：

```json
{"id":"S001","source_ref":"example / abstract / sentence 1","source":"The results suggests that the treatment significantly reduce inflammation in 8 of 10 mice, which may indicates a potential therapeutic effect [4].","polished":"The results suggest that the treatment significantly reduces inflammation in 8 of 10 mice, which may indicate a potential therapeutic effect [4].","action":"edit","categories":["grammar"],"reason":"Correct subject–verb agreement and verb forms: results suggest, the treatment reduces, and may indicate.","uncertainty":""}
```

未修改记录示意：

```json
{"id":"S002","source_ref":"example / abstract / sentence 2","source":"No significant difference was detected under the tested conditions.","polished":"No significant difference was detected under the tested conditions.","action":"keep","categories":["none"],"reason":"","uncertainty":""}
```

示例只说明接口，不属于任何正式评测案例。

## 2. 可选术语表

`--termbase` 接收 UTF-8 JSON，顶层含 `terms` 数组：

```json
{
  "terms": [
    {
      "canonical": "machine learning model",
      "aliases": ["machine-learning model"],
      "full_form": "machine learning",
      "abbreviation": "ML"
    }
  ]
}
```

`canonical` 必填，`aliases` 可省略。脚本将别名仍在改文中出现列为错误。只有提供 `full_form` 与 `abbreviation` 时才检查英文首次出现定义；未知全称留空或不提供，不得猜测。

术语表有内部冲突、同一别名对应多个规范词、一个规范词被列为另一规范词的别名、同一缩写对应多个全称或全称不可靠时，不运行强制替换。脚本将可确定识别的结构冲突列为 `termbase_conflict`；将冲突写入 `uncertainty`，必要时仅完成其余安全修改。

## 3. 审计命令与退出码

```bash
python "<skill-dir>/scripts/fidelity_audit.py" \
  --source "<原文 UTF-8 文件>" \
  --target "<完整改文 UTF-8 文件>" \
  --edits "<逐句 JSONL>" \
  --report "<输出 JSON>" \
  --termbase "<可选术语 JSON>" \
  --require-full-coverage \
  --strict-warnings
```

`--edits`、`--termbase` 和 `--require-full-coverage` 在语法上可选，但正式交付必须使用逐句记录并要求完整覆盖。`--strict-warnings` 将限定语、否定词及记录顺序等警告纳入退出码；正式交付前使用。

退出码：

- `0`：已执行的自动检查通过；
- `1`：至少一项保真、覆盖、记录或严格警告检查未通过；
- `2`：文件不存在、JSON/JSONL 无效、UTF-8 解码失败或参数无法执行。

报告中的 `status` 为 `pass`、`fail` 或 `error`。`pass` 只表示确定性的文本检查通过，不证明科学内容正确，也不代表正式评测得分。

## 4. 自动检查范围

脚本执行以下检查：

- 数字、科学计数法、数值与常见单位组成的多重集合差异；
- 行内/独立公式、常见数学环境的逐字差异（仅统一换行符），以及 LaTeX/Bohr 引用键差异；
- 数字引用和常见图、表、公式文字指向差异；
- 每条修改记录的原文与改文能否在相应完整文件中定位，编号是否唯一，`keep` 是否确为未修改；
- 开启完整覆盖时，记录是否覆盖原文和改文的全部非空白字符，是否出现未记录的新内容或遗漏；
- 可选术语别名、术语表结构冲突和英文缩写首次出现形式；
- 常见中英文限定语与否定表达的数量变化，作为需要回读的警告。

为避免仅凭全文总数掩盖局部错位，脚本还逐条比较数字、公式、引用和指向。任何局部差异都应回到原句检查，而不是利用另一句中的相同标记抵消。

## 5. 已知限制与必须人工回读的事项

脚本不是语义模型，也不声称能证明意义完全不变。中文数词、复杂统计排版、作者—年份引文的全部变体、任意数学宏、跨句否定scope、因果含义和代词指代仍须逐句回读。数字或限定语相同也不保证逻辑未变。

若为了格式转换而有意改变受保护文本，应停止自动润色流程并取得任务授权；不得通过删除检查、放宽脚本或手写假报告来制造通过状态。实际无法解决的差异保留在报告和 `result.json` 的不确定性中。

## 6. 平台结果文件

`/app/output/result.json` 必须读取并遵循当前 `/input/case.json` 的 `output_contract`，包含全部原始合同字段及准确的 `case_id`。常见内容包括主结果路径、状态、来源、不确定性、修改记录和审计报告，但实际键名、嵌套和状态枚举以题目为准。

如输出合同要求内嵌完整正文，应同时内嵌并保存可编辑文件；如要求文件路径，使用真实生成文件。材料不足时提供诚实部分结果，不能为通过字段检查而编造内容。材料缺失、无法判断和运行失败分别记录为 `material_missing`、`needs_human_review`、`execution_error` 或合同规定的等价状态，并说明影响范围。平台自行生成对照和评分，本技能不生成基准分数、白板或所谓官方案例答案。

## 7. 用同一份逐句记录生成改稿

```sh
python "<skill-dir>/scripts/fidelity_audit.py" \
  --source "/app/work/original.md" \
  --edits "/app/output/change-log.jsonl" \
  --target "/app/output/polished.md" \
  --report "/app/output/fidelity-audit.json" \
  --assemble --strict-warnings
```

用新路径保存改稿，原稿可用 UTF-8 或 UTF-8 BOM，换行统一为 LF。每条 `source` 与该快照的原文一致。需要保留的标题、表格、代码和原句同样纳入记录，单元之间的原始空白自动继承。候选稿完成全量审计后写出。漏项、乱序、已有目标文件与无效记录会阻止生成，并报告问题位置。

`edit_claim_scope` 按句列出限定、否定和关系词变化。核查实际主语、范围、因果强度和否定归属。图号面板及 LaTeX 引用命令的前后注记也参加比较。原稿字节哈希为 `inputs.source.original_bytes_sha256`，逐句记录字节哈希为 `inputs.edits_sha256`。

文件交付完成后，用常规审计命令加入 `--case` 与 `--result`，检查赛事 `case_id` 和所有声明的顶层字段，包括 schema 可选字段。字段类型、嵌套规则及主产物填写仍按原合同逐项核验。
