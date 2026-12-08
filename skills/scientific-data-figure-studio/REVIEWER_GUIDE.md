# Reviewer Guide（5 分钟离线复核手册）

```bash
# 1. CLI 冒烟（零 __pycache__ 写入）
python3 -B scripts/chart_engine.py --help
python3 -B scripts/chart_engine.py init --help
python3 -B scripts/chart_engine.py edit-svg --help
python3 -B scripts/chart_engine.py build --help

# 2. 全量离线单测（覆盖新建图、SVG 保源编辑、转曲拦截、截断基线拦截、严格契约）
python3 -B -m unittest discover -s tests -v

# 3. 同输入离线消融基准（合成样本，非正式评测案例）
python3 -B benchmarks/run_ablation.py
```
