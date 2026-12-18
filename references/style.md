# Style and layers

## Layers (created by `technical_drawing.py` if missing)

All under the parent layer `Technical Drawing` (names and values come from the `STYLE` block):

| Layer | RGB | Plot weight | Use |
|---|---|---|---|
| `Outline` | 0, 0, 0 | 0.40 mm | joined outer silhouette (thick) |
| `Lines` | 0, 0, 0 | 0.13 mm | every Make2D curve (thin) |
| `Dimensions` | 120, 120, 120 | 0.13 mm | dimensions |
| `Print Frames` | 255, 255, 255 | 0.13 mm | equal-size frames for export (`TD_Print_*`) |
| `Fills::Light` | 229, 229, 229 | — | top faces (+-Z) |
| `Fills::Medium` | 196, 196, 196 | — | front faces (+-Y, seen in the Front view) |
| `Fills::Dark` | 163, 163, 163 | — | side faces (+-X) |
| `Fills::Gradient` | = Medium | — | gradient hatches (their colors live in the hatch) |
| `Analysis Preview` | 128, 128, 128 | — | temporary colored copies made by `analyze()`; deleted with the preview |

If a layer already exists, its color and weight are kept (except when `set_fill_color` recolors the fill layers).

## Fill colors
- One base color + three lightness levels in CIELAB L* (perceptual lightness, 0 black - 100 white), with even steps:
  `STYLE["fill_color"]` (None = grays) and `STYLE["fill_lightness"]` = (91, 79, 67) for light / medium / dark.
- The base color's hue and saturation are kept; only L* changes. When a saturated color can't be that light on screen,
  it is desaturated just enough to fit (never clipped channel by channel, so the hue doesn't shift).
- Examples with the default levels: red base (200, 60, 60) -> 255,222,217 / 255,175,166 / 255,123,113;
  blue base (60, 110, 200) -> 223,228,255 / 177,193,255 / 123,160,255. With `lightness=(85, 70, 55)` the same red
  gives 255,199,192 / 255,137,127 / 226,83,79 (stronger, less pastel).
- The soft default was chosen over stronger levels on purpose: the earlier grays (230 / 190 / 105) had a much bigger
  jump to the dark tone, which made side faces look heavy.
- Optional accent: to highlight one part, give it its own base color by hand (e.g. greens) and use it only on that
  part. If the user asks for "grays only", don't use accents.

## Look
- Isometric, clean lines, no real shading: volume comes from flat tones.
- Thick silhouettes and outer contours, thin interior edges.
- Dimensions thin and gray on boards (`presentation`), black with arrows on shop drawings (`technical`); never colored.
- White faces are simply the background.
- Top faces are the lightest. Some boards leave the top rim of thin-walled parts (e.g. the edge of a box with a lid)
  white instead; confirm if in doubt.
- Typical export: Rhino -> PDF (print each `TD_Print_*` frame at the same scale) -> image/layout software.

## Fill tone rule: one fixed tone per 3D face
The tone belongs to the FACE, not to the view: the same face has the same tone in the isometric, the elevations and
the plan. That gives every drawing of a set the same visual language. (An earlier version picked the tone from the
camera of each view, so the face facing the camera turned dark in the front view and medium in the isometric.)

| Face orientation (dominant axis of the normal, sign ignored) | Tone | Layer |
|---|---|---|
| top / bottom (+-Z) | light | `Light` |
| front / back (+-Y, the faces seen in the Front view) | medium | `Medium` |
| left / right sides (+-X) | dark | `Dark` |
| curved face whose normal crosses from one row above to another | gradient | `Gradient` |

- Axes: the block's own axes for block instances (nested blocks are flattened into the outer block's axes); world
  axes for loose objects.
- Classification (`analyze`): the normal is sampled on a 5 x 5 grid inside each (trimmed) face plus its center. All
  samples in one class -> that tone. Samples in different classes -> gradient. So a front panel bulging 15 mm over
  400 mm stays medium, while a cylinder, a fillet between top and front or the wall of a hole gets a gradient.
- Manual fixes live in `td_faces_fix` ("sub:face=tone;...") and always win; `set_face_tone` writes them from the
  faces selected in the preview.
- In orthographic views most of the drawing ends up in one tone (the front elevation is mostly medium, the plan mostly
  light): that is intended. Contrast comes from the isometrics and from curved or oblique faces.

## Faces used by `analyze` and `fills`
Before anything else, coplanar neighboring faces of each piece are merged (`Brep.MergeCoplanarFaces`). After a boolean
union, the side of a seat and the side of a leg are often two faces on one plane; Make2D draws no edge between them, so
two hatches there would leave a visible hairline seam. A signature of the face layout (`td_faces_sig`) is stored with
the tones: if the geometry changes, the tones are recomputed and stale manual fixes are dropped with a warning.

## See-through openings (`lines`)
The drawing's closed areas (`CreateBooleanRegions`, not combined) are probed with rays against the model meshes moved
into the drawing's position. An area where no ray hits anything is background seen through an opening, and its loop is
added to `Outline`. Open-ended gaps (between chair legs, under an arch) are already part of the outer contour.

## How the fills are built (`fills`)
1. Each source brep is moved into view space (change of basis with right / up; z grows towards the camera) and its
   box is matched to the Make2D drawing's box. If they differ by more than the tolerance (2 mm scaled to file units),
   the step stops and asks.
2. Faces whose mesh has no triangle facing the camera are skipped (back faces of closed solids). Open surfaces are
   never culled.
3. Planar faces with a solid tone: the exact edge loops are projected (converted to NURBS first: a projected arc must
   become an ellipse). Curved faces: the camera-facing triangles of a render-quality mesh, and their outline.
4. Depth order: for every pair of faces whose outlines overlap, a point inside the overlap (and outside the holes of
   both faces: a frame's front face must not be sampled inside its own opening) is found and a ray measures
   both faces' depth there. That gives "A is behind B" edges; a topological sort (ties and cycles broken by average
   depth) gives the draw order. Hatches get negative draw orders, back to front, so lines (order 0) stay on top.
5. Gradients: every camera-facing mesh vertex gets a color that blends the side / front / top colors by the squared
   components of its normal (in piece axes), so it meets the neighboring flat faces with exactly their tone. The 2D
   direction along which that color changes most is found by testing every 5 degrees, and the face is cut into 6 bands
   along it. Stops = the 6 band averages plus copies at 0 and 1. **Rhino 8 only displays a gradient correctly with at
   most 8 stops and with stops exactly at 0 and 1**; otherwise the end of the gradient shows a wrong flat color.
6. Hidden parts are not trimmed: they stay as hatches underneath the faces in front of them.
Limitations: meshes are ignored ("unsupported" in the log); a loose (non-block) rotated object uses world axes.

## Dimensions
### Two looks (`STYLE["dim_mode"]`, stored in the document as `td_dim_mode`)
| | `presentation` (default) | `technical` (`STYLE_TECHNICAL`) |
|---|---|---|
| Color (layer `Dimensions`) | gray 120,120,120 | black |
| Ends | short bars, no extension lines | filled arrows (`SolidTriangle`), extension lines to the object |
| Decimal separator | `.` | `,` (ISO) |
| Text height | 2 % of the job's largest drawing | 2.5 % |
Short segments use a `<style> tight` copy with dots instead of arrows (ISO 129-1 allows dots where space is short).
Centre marks of radial dimensions are off (`CenterMarkType = None`).

### What gets dimensioned (`features=True`, default)
Everything is read from the 3D breps of the job, in three passes:
1. **What each view shows.**
   - Cylindrical faces (`TryGetCylinder`) are grouped by axis line + radius. Twelve 30-degree sectors sampled on the
     face: all 12 = whole circle; 6 or more = half circle (has a centre worth locating); fewer = fillet.
     Convex vs concave from the face normal (`BrepFace.NormalAt` already follows the face orientation).
   - A circle counts as shown face-on only if the Make2D drawing really has an arc/circle there (hidden ones are not).
   - A convex whole cylinder counts as shown lengthwise if two silhouette lines at +-r are in the drawing.
   - Planar faces square to a world axis give "levels"; a level counts in a view only if the drawing shows it as an
     edge-on line. Both straight sides of a slot or rounded end (centre +- r) are removed: the arc gives them.
2. **Where each thing goes** (`dim_view_pref`: front, top, right, left, back): holes and arcs in the first view that
   shows them face-on; shafts first lengthwise. Each world axis gets its chain in the first view that shows levels on
   it, and its overall size in that same view. An outer round diameter (a turned part) cancels the overall sizes of
   the two axes across it.
3. **Draw**, per view, rows from the drawing outwards (below = widths, left = heights, `dim_offset_mult` 4.5 text
   heights to the first row, 2.6 between rows):
   - chain of steps (longest segment auxiliary, `(<>)`),
   - positions of hole / slot-end centres from the reference edge (`baseline`; `chain`; more than
     `dim_ordinate_after` = 4 values -> ordinates, one row with leaders spread 1.5 text heights apart),
   - overall size.
   Then diameters (`n× Ø<>`) and radii (`n× R<>`): the leader tries 13 directions (or each arc of the group) and keeps
   the first whose text and leader touch nothing. Small circles put their text outside the drawing, big ones inside.
   Shaft diameters are linear dimensions across the silhouettes at mid length, text `Ø<>`.
   Extension lines start on real points of the drawing (a rounded corner doesn't leave them floating), with the
   measured coordinate snapped to the box side so values stay exact.
4. **Clashes** (`_declutter`): every new dimension is exploded into segments + text rectangles. A linear text crossed
   by any other line (other dimensions, the drawing) or touching another text slides along its line (0.5, 0.3, 0.7...
   of the span), then moves 1.1 text heights beside it. Left as is and logged (`still crowded`) if nothing works.
- Parts mostly not square to the world axes (< 60 % of planar area facing an axis): no hole positions (they would be
  measured against the bounding box). Chains still use the square faces (a chair with tilted slats keeps its legs).
- `features=False` gives the v1 behaviour: overall size per view, optional `chain=True` partials from the 2D lines.

### On request (`add_dimension`)
Object names, ids or points; `near` / `center` / `far`; first view that shows the axis; one row outside everything
already on that side; tagged `td_manual` with the request itself, so `dimensions(redo=True)` places it again.

### Style details
- **Ends (`STYLE["dim_ends"]`):**
  - `"bars"` (default): no arrows; a short bar across each end of the dimension line, sticking out
    `dim_bar_frac` (0.5) text heights on each side, so the dimension reads like an H with short legs and floats
    beside the drawing. Built with Rhino's fixed-length extension lines (`FixedExtensionOn`,
    `FixedExtensionLength` = `ExtensionLineExtension` = bar): the bar length doesn't depend on the distance to the
    object, and the dimension stays native and editable.
  - `"dots"`: small dot terminators (1/3 of the text height, inside), no extension lines.
  - `"classic"`: `dim_arrow` terminators (e.g. `"Tick"`) with full extension lines (offset ~0.4 and overshoot ~0.2
    text heights). Heavier on presentation boards.
- **Text size:** a fraction of the largest drawing **of each job** (same in every view of one model; a small model in
  the same file as a big one gets its own, smaller style `TD Dims <h>` / `TD Dims T <h>`, named with 2 decimals).
- `override={(job, view, "w"|"h"): "text"}` replaces an overall text without touching the drawing.
- Non-isometric views only.

## Line weights in technical mode
- ISO 128: visible edges thick, everything else thin. With technical dimensions, Make2D curves whose samples all
  lie (0.15 mm) on a visible edge of Rhino's `HiddenLineDrawing` (tangent edges off) move to `Visible Edges`
  (0.40 mm, as the outline); tangent edges of fillets and seams stay on `Lines` (0.13 mm). Presentation mode moves
  them back. Done after the dimensions of each run.

## Centre and hidden lines
- Layers `Center Lines` and `Hidden Lines` (black, 0.18 mm) with the skill's linetypes `TD Center` (8 dash, 1.5 gap,
  1 dot, 1.5 gap mm on paper) and `TD Hidden` (3 dash, 1.5 gap). Patterns are scaled per object
  (`LinetypePatternScale` = model mm per paper mm: text height / 3.5 mm, or the sheet scale).
- Crosses: one per centre of whole circles seen face-on (concentric circles share it), half-length = biggest radius
  + 3 mm (paper), drawn as four arms from the centre so they cross on long dashes. Axes: whole cylinders lengthwise,
  convex with both silhouettes shown (shafts, pins) or any when the view has hidden lines (holes); collinear pieces
  joined; 3 mm past each end; two halves from the middle.
- After all dimensions of a view are placed, centre lines are interrupted where a dimension text sits on them
  (gap 0.3 x text height).
- Hidden lines: Rhino's `HiddenLineDrawing` per view (tangent edges off), segments with Hidden visibility moved onto
  the drawing by matching the visible bounding box; bits shorter than 0.5 mm on paper are dropped.
- Both carry `td_aux` ("center"/"hidden") besides the view tag: they move with their view but are never drawing lines
  (no levels, extremes, fills or sheet alignment from them); dimension texts and leaders treat them as obstacles.

## Sheet (`sheet()`)
- Paper ISO 216 landscape (A4 297x210 ... A0 1189x841) drawn at the chosen scale in model space: a thin paper edge,
  a wide border (layer `Sheet::Frame`, 0.7 mm) 20 mm from the left edge and 10 mm from the others (ISO 5457).
- Scale from ISO 5455: 10:1, 5:1, 2:1, 1:1, 1:2, 1:5, 1:10, 1:20, 1:50, 1:100, 1:200, 1:500. Tried from the largest:
  at each one the job's dimensions are redone with `sheet_text_mm` (3.5 mm) text on paper and the layout is checked
  against the area inside the border above the title block (border minus 46 mm).
- First angle (ISO 128-3 / ISO 5456-2): front view in the middle, top view below it (same X), right side view on its
  left and left side view on its right (same height), 12 mm (paper) between views. The isometric goes in the free
  lower-left corner (below the side view, left of the top view) or, without those views, on the right.
- Under each view: its name in capitals (3.5 mm) and the scale (2.5 mm); the isometric says REFERENCE. 15 mm are
  kept under every view for this.
- Title block 180 x 40 mm at the lower right (ISO 7200 fields): title + drawing number; material, general tolerance,
  units, scale; owner, author, date, sheet n/N and the first-angle symbol (truncated cone: front view with the big
  end on the left, end view with two circles to its right). Labels 1.8 mm, values 3.5 mm, title 5 mm.
- Everything drawn is tagged `td_sheet=<job>` on `Sheet::Lines` / `Sheet::Frame`; the job's print frames are removed.

## Layout
- Rows = jobs (each model or configuration); columns = views in the requested order (isometric, front, top, side).
- Equal frames: largest drawing side (with dimensions) x (1 + 2 x 7 %), rounded up to multiples of 50 mm (scaled to
  file units), with a 20 % gap. Each frame is centered on its drawing.
- Frames are named `TD_Print_<job>_<view>` on `Print Frames`.

## Manual touches
- **Lines:** users sometimes swap individual curves between `Outline` and `Lines` by hand; leave that fine hierarchy to them.
- **Tones:** if a face should read differently (e.g. a thin edge seen almost edge-on), fix that face with
  `set_face_tone` so it stays consistent in every view, instead of recoloring one hatch in one view.
