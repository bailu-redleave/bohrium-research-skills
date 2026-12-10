# Domain Rules & Visual Grammar — Scientific Schematic Studio

## 1. Visual Grammar for Scientific Relations
| Relation key | Line style | Endpoint geometry | Default color | Semantic use |
|---|---|---|---|---|
| `activate` / `promote` / `induce` | Solid | Filled sharp triangle (`->`) | `#0369A1` | Up-regulation, positive stimulation |
| `inhibit` / `repress` / `suppress` / `block` | Solid | Perpendicular T-bar (`-\|`) | `#C2410C` | Blockade, repression, antagonism |
| `catalyze` / `mediate` | Dash-dot | Hollow diamond | `#0F766E` | Enzymatic catalysis, co-factor mediation |
| `bind` / `interact` | Solid | Hollow circles on both ends | `#6B21A8` | Direct physical binding / complex |
| `transform` / `flow` / `sequence` | Solid | Chevron / triangle | `#1E293B` | Chemical conversion, workflow step |
| `bidirectional` | Solid | Dual triangles (`<->`) | `#334155` | Reversible reaction / equilibrium |
| `feedback` | Dashed | Filled triangle | `#B45309` | Regulatory feedback arc |
| `indirect` / `uncertain` | Dashed / Dotted | Open V-arrow (+ `?`) | `#475569` / `#64748B` | Multi-step or hypothesized link |

> All endpoints are emitted as **inline SVG geometry** computed from exact tangent vectors so arrows and T-bars render identically in PyMuPDF, CairoSVG, Inkscape, Chromium, LibreOffice, and Illustrator without `<marker orient="auto">` loss.

## 2. Node Shapes
- `rounded` (default) / `rect`: generic module, step, entity, condition
- `pill` / `stadium`: start/end state, stimulus, metabolite, input/output
- `ellipse` / `oval`: protein, enzyme, receptor, cytokine
- `diamond`: decision gate, checkpoint, QC branch
- `hexagon`: macromolecular complex, catalyst, hub node
- `cylinder`: database, dataset, archive, buffer pool

## 3. Journal Print & Accessibility Floor
- **Selectable vector text**: real `<text>` / `<tspan>` elements (`svg.fonttype = 'none'` for Matplotlib charts; `pdf.fonttype = 42`).
- **Minimum print font size**: `>= 7.5 px` (`~6 pt` at single/double column); body labels default `13 px`, subtitles `10.5 px`.
- **Minimum stroke width**: `>= 0.5 px` (`0.5 pt` journal print floor); edges default `1.8–2.4 px`.
- **Raster preview resolution**: `300 DPI` PNG with non-blank ink ratio verification (`0.005 <= ink <= 0.96`).
- **Colorblind safety**: default Okabe-Ito palette; raw red + green pairs trigger automatic accessibility warnings.
- **Standard SVG layers**: `layer-background`, `layer-title`, `layer-compartments`, `layer-edges`, `layer-nodes`, `layer-edge-labels`, `layer-annotations`, `layer-legend`, `layer-footer`.

## 4. Source-Preserving SVG Edit Ops (`mode: "svg_edit"`)
`replace_text`, `replace_color`, `set_stroke_width`, `set_font_family`, `italicize_terms`, `move_element`, `scale_rect_bar`, `set_attr`, `add_text_annotation`, `delete_element`.
