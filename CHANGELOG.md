# Changelog

## v2 (2026-12-17): real dimensions

Dimensions are now read from the 3D model instead of the 2D lines.

- Centre lines (ISO 128-2, long dash dot): a cross on every whole circle seen face-on (one per centre), one axis
  along shafts and pins (a stepped shaft gets a single axis), 3 mm past the part on paper. On with technical
  dimensions (`STYLE["center_lines"]`).
- `hidden_lines(job, views)`: hidden edges as thin dashed lines, per view and on request (Rhino's hidden line
  engine); holes seen from the side then get their axis too.
- The skill's own linetypes (`TD Center`, `TD Hidden`) with the pattern scaled per object so dashes print at their
  paper length at the drawing's scale (sheets rescale them).
- Centre and hidden lines never count as drawing lines (dimensions, fills and sheets ignore them) and dimension
  texts avoid them; centre lines cross on long dashes and are interrupted under dimension texts.
- Technical mode follows ISO 128 line weights: every real visible edge is thick (layer `Visible Edges`, found with
  Rhino's hidden line engine without tangent edges); tangent edges of fillets stay thin. Presentation mode keeps the
  thick outline and thin inner lines.
- `add_dimension`: a requested size that already follows from the automatic dimensions (in any view, along the
  same axis) is shown as auxiliary `(...)`, so the drawing is never over-dimensioned.
- Sheets: the layout counts the real size of dimension texts and keeps 4 mm clear of the border.
- Diameters of holes (`n× Ø`), one per size, in the view that shows them as circles.
- Diameters of shafts and pins along the part (turned-part style); an outer round diameter replaces the overall sizes across it.
- Radii of fillets, rounded ends and slot ends (`n× R`).
- Positions of holes and slot ends from one reference edge (`baseline` or `chain`); more than 4 on one axis switch to ordinate dimensions.
- Steps and thicknesses as a chain between planar faces seen edge-on; the longest segment is an auxiliary `(...)`.
- Every value once across the views; each overall size in the view that holds its chain.
- Clash removal: dots and outside text on short segments, texts slid away from crossing lines, leaders that try several directions; remaining crowded texts are logged.
- Two looks: `presentation` (gray, bars) and `technical` (black, arrows, decimal comma), stored in the document.
- `add_dimension(a, b, ...)`: dimensions on request between named parts, ids or points (`near`, `center`, `far`), kept when the automatic ones are rebuilt.
- Parts not square to the world axes get diameters, radii and overall sizes only, with a warning.
- Fixes: a job that already has dimensions is never duplicated; dimension style names carry the exact text height.
- Tested on six real furniture models (shelf unit, chest of drawers, desk, cantilever chair, coffee table, bed):
  discs (knob rosettes, washers, round feet) are dimensioned face-on, not as shafts; equal shafts behind each other
  get one `n×` dimension; text clash detection uses the real text size (Rhino's exploded text is not scaled);
  runs of three or more short segments stagger their texts on two levels; texts keep a clear gap between them.

- Independent review rounds (17 drawings): tiny steps inside a chain are joined instead of stacked on three levels;
  whole mm for big objects and auxiliary values that make every chain add up; chains whose lines come from the top
  go above the drawing; leaders ranked by lines crossed and length, with a last resort outside every row; thin
  totals and ordinate texts handled; no bounding-box sizes for parts turned in plan.
- `sheet()`: ISO paper at a standard scale, first-angle layout, ISO 7200 title block with the projection symbol,
  view titles with the scale, dimension text at 3.5 mm on paper.

## v1 (2026-12-14): first release

Make2D views, thick outer outline, three-tone fills fixed per 3D face with gradients, any base color, overall dimensions, equal print frames.
