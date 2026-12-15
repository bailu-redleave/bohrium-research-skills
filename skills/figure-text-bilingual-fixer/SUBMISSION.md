# SUBMISSION — `figure-text-bilingual-fixer`（G04｜科研绘图文字修正与中英双语排版 `v2.4.1`）

## 好任务
本 Skill 面向 G04 科研图文字修正与中英双语排版任务，覆盖四类真实高频科研图精修场景：
1. **生物/机理图定点拼写与大小写修正**（如 `MAPs → MMPs`、`mW ≠ MW`，要求复杂生物结构、箭头与配色零破坏）；
2. **整张算法流程图按已确认 `terms.json` 全量翻译**（兼顾中文笔画清晰度、`keep_terms` 冻结与拓扑忠实度）；
3. **横版流程图多处文字、希腊字母、上下标与科学公式修正**（`°C`、`±`、`≤`、`≥`、`μ`、`cm⁻²`、`CO₂`）；
4. **技术路线长标题 2 行平衡重排（保留全部科学限定语）与多余阈值彻底无残影删除**。

典型输入为 `/input/case.json`、`/input/task.md`、`/input/original.png`、`capability_scope.json`、`font_rules.json` 及可选 `terms.json`；期望产出严格服从 `output_contract`，在 `/app/output/` 交付任务指定唯一语言版本的更新图（默认 `figure.png`）、逐项核对台账 `labels_check.json` 及 `result.json`。明确不处理：无参考词表时的自由科学术语自译、超出中英双语范围的其他语种、以及未经授权篡改原图实验数据曲线或图形拓扑。

## 好作品
`v2.4.0` 采用**视觉优先主轨 + 只读原分辨率审计 + 零假阳性契约门禁**架构：
- **入口 `SKILL.md`**（约 53 行高信噪比 3 步闭环）：
  1. `scripts/label_fix_guard.py init`：只读盘点输入、解析 `environment/resources.yaml` 与容器字体、零截断导出完整 `terms.json` / `keep_terms` 与就绪提示词包 `edit-prompt-pack.md`，生成可选 `grid_overlay.png` 与 `labels-spec.starter.json`（默认 `edit_mode: "model_direct"`）。
  2. **视觉优先轨道 A 主修 + `audit` 原分辨率核查**：调用平台生图/编辑模型生成 `/app/work/candidate_1.png`，运行只读 `audit` 输出 `Before | After | Diff(×5)` 审核板与 100% 原分辨率 2×2 分块图（`audit_tiles/`）；若 1–2 处有瑕疵直接做定点二轮模型精修；目视确认文字、排版与非目标图形保真后直接交付 `/app/output/figure.png`（避免手估像素框裁切长标题或引入羽化方框接缝）。仅当非目标图形明显漂移时按需启用零移位 `composite` 零漂移回贴，或无生图模型时使用确定性 `scripts/typeset.py` 兜底。
  3. `scripts/label_fix_guard.py build` + `verify_labels_fix.py`：仅对客观 Harbor 契约条件（成品图有效非空且已改动、无多余未要求语言变体 PNG、`en` 模式零中文、完整核验台账、`result.json` 路径与完成态）执行硬检查，将启发式像素/词表/混合英文提示严格限定为非阻断 `warnings`，杜绝假阳性 `status: "partial"`。

## 好效果
- **本地单元测试与消融探针**：覆盖 `model_direct` 视觉优先交付、只读 `audit` 原分辨率分块图、零假阳性 `warnings` 降级、二轮回贴兼容性、精确像素并集羽化回贴、双语/删除/上下标与 `en` 零中文门禁，全部通过；
- **本地盲测**：达到 `BUILD PASS`、`VERIFY PASS`、`outside_changed_pixels = 0`、`SEAM DeltaE = 0.0`；
- **洁净室预检**：`preflight_skill.py --smoke-help` 0 错 0 警，全文本 UTF-8 LF，无 BOM/CRLF/二进制或 `.pyc` 残留。
- **诚实限制**：若平台生图模型自身在极密集小字上多次生成仍存在笔画模糊，需要目视复核后切换大号清底重排；本 Skill 在 `labels_check.json` 与 `warnings` 中如实披露诊断信息，不伪造未执行的检查。
