# 科研图标签与双语排版复核指南

先按 [README](README.md) 构建示例。

打开 `output/figure.png` 与 `work/audit_sheet.png`。确认横轴文字为 Pressure (kPa)、单位大小写和字体正确、框外图形未变。确认后将 `work/labels-spec.json` 中标签的 `verified_in_figure`、顶层的 `font_rules_followed` 和 `non_target_graphics_preserved` 设为 true。

从技能根目录执行以下命令，D 替换为刚才生成的具体示例目录。

```bash
D=../demo-06/local-demo-实际目录名
python3 -B scripts/label_fix_guard.py build --case "$D/input/case.json" --input "$D/input" --work "$D/work" --output "$D/output" --spec "$D/work/labels-spec.json" --strict
python3 -B "$D/output/verify_labels_fix.py" "$D/output"
```

对照 `labels_check.json` 分别核对框外变化、保护区变化和各框可见变化。只有文件校验与目视检查都通过后再交付。

## 复核异常情况

试用示例后检查横轴 Pressure (kPa)。再从 `tests/test_r8.py` 核对全透明像素变化不会被计为白底可见字形。
