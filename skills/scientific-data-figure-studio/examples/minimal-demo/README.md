# Minimal Synthetic Demo（示意样例，非正式评测案例）

> **声明**：本示例为人工合成的最小调用示意，不冒充正式评测案例或官方结果。

```bash
export SKILL_ROOT="/skills/weekly-skill"

# 1. 数据画像 + 现有 SVG 体检 + 早期检查点
python3 -B "$SKILL_ROOT/scripts/chart_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output

# 2. （若修改已有 SVG）保源编辑（保留未改动图层/ID/viewBox）
python3 -B "$SKILL_ROOT/scripts/chart_engine.py" edit-svg \
  --svg /input/source.svg --ops "$SKILL_ROOT/assets/svg-edit-template.json" \
  --out /app/work/edited.svg --log-out /app/work/svg-changelog.json

# 3. 渲染可编辑 SVG/PDF/300 DPI PNG + 双向溯源 + 六类审计
python3 -B "$SKILL_ROOT/scripts/chart_engine.py" build \
  --spec /app/work/chart-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --input /input --work /app/work --output /app/output
```
