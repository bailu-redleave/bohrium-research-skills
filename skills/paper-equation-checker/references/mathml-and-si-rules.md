# MathML 转换、变量来源标签与 SI 量纲参考

## 1. 支持的 MathML 节点
`<math>`, `<mrow>`, `<mstyle>`, `<mpadded>`, `<semantics>`, `<mfrac>`, `<msup>`, `<msub>`, `<msubsup>`, `<mmultiscripts>`, `<msqrt>`, `<mroot>`, `<mover>`, `<munder>`, `<munderover>`, `<mfenced>`, `<mtable>/<mtr>/<mtd>`, `<mi>`, `<mn>`, `<mo>`, `<mtext>`, `<mspace>`；若 `<annotation encoding="application/x-tex">` 存在则优先保留出版商原生 TeX。

## 2. 变量定义来源（`definition_origin`）
- `author_defined`：原文明确定义（附 `location` + 逐字 `evidence`）
- `context_inferred`：上下文合理推断
- `standard_constant`：公认数学/物理常数（$\pi, e, k_B, h, c$）
- `unreported`：原文未给出定义（不得伪装成 `author_defined`）

## 3. 内置 SI 单位表（`[M, L, T, I, Θ, N, J]`）
支持 `1, rad, deg, m, km, cm, mm, um, nm, kg, g, mg, ug, s, ms, us, ns, min, h, A, mA, uA, K, mol, mmol, L, mL, Hz, kHz, MHz, GHz, N, kN, Pa, kPa, MPa, GPa, J, kJ, eV, MeV, GeV, W, mW, C, V, mV, kV, Ohm, F, T`，支持 `*`、`/` 与小整数幂 `^`。
