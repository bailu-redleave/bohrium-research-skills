# Minimal Synthetic Demo（示意样例，非正式评测案例）

> **声明**：仅用于展示接口与流程，非正式评测案例。

```bash
export SKILL_ROOT="/skills/weekly-skill"
python3 -B "$SKILL_ROOT/scripts/equation_engine.py" init --case /input/case.json --input /input --work /app/work --output /app/output
python3 -B "$SKILL_ROOT/scripts/equation_engine.py" verify --checks "$SKILL_ROOT/assets/verify-template.json" --out /app/work/v.json
python3 -B "$SKILL_ROOT/scripts/equation_engine.py" build --spec /app/work/equation-spec.json --answer-file /app/work/answer.md --case /input/case.json --work /app/work --output /app/output
```
