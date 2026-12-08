# Minimal Synthetic Demo（示意样例，非正式评测案例）

> **声明**：本示例使用人工构造的最小合成输入说明接口与完整调用流程，**不冒充任何正式评测案例或官方结果**。

## 调用步骤
```bash
export SKILL_ROOT="/skills/weekly-skill"

# 1. 索引材料、核验 SHA-256、分拣未供像素图缺口并写入早期 partial 检查点
python3 -B "$SKILL_ROOT/scripts/figure_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output

# 2. （定量图可选）对数/线性轴或比例尺标定（模板见 assets/calib-template.json）
python3 -B "$SKILL_ROOT/scripts/figure_engine.py" digitize \
  --calib "$SKILL_ROOT/assets/calib-template.json" \
  --out /app/work/demo_calib_out.json \
  --csv-out /app/work/demo_calib_points.csv

# 3. 精读真实图片并编辑 /app/work/figure-spec.json 与 /app/work/answer.md 后构建交付物
python3 -B "$SKILL_ROOT/scripts/figure_engine.py" build \
  --spec /app/work/figure-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

## 示意输出（`result.json` 精简结构）
```json
{
  "case_id": "DEMO-01",
  "status": "answered",
  "result": {
    "figures": [{"figure_id": "demo-fig1", "figure_type": "curve", "is_quantitative": true}],
    "literal_tables": [{"paragraph_id": "DEMO-T1", "numeric_fidelity_check": {"exact": true}}],
    "unprovided_figures": [{"figure_label": "FIG. 2", "pixel_file_supplied": false}],
    "quality_scorecard": {"required_images_covered": "1/1", "claims_grounded_rate": 1.0}
  },
  "claims": [
    {"claim_id": "CL-001", "kind": "pixel_approximate", "source_id": "DEMO-PAPER", "location": "artifacts/demo-fig1.png"}
  ],
  "uncertainties": {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []}
}
```
