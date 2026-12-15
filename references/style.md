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
- Thin gray dimensions; no colored dimensions.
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
- **Layer and color:** `Dimensions` (gray 120,120,120), thin lines, text in the same gray.
- **Style** `TD Dims <text height>` (a copy of `Millimeter Architectural` if it exists, Arial): text **inside** the
  line (`InDimLine`, centered; the line breaks around the text), rotated 90 degrees on vertical dimensions. One
  decimal, trailing zeros removed (90, 1103.7). Decimal separator from `STYLE` ("." by default).
- **Ends (`STYLE["dim_ends"]`):**
  - `"bars"` (default): no arrows; a short bar across each end of the dimension line, sticking out
    `dim_bar_frac` (0.5) text heights on each side, so the dimension reads like an H with short legs and floats
    beside the drawing. Built with Rhino's fixed-length extension lines (`FixedExtensionOn`,
    `FixedExtensionLength` = `ExtensionLineExtension` = bar): the bar length doesn't depend on the distance to the
    object, and the dimension stays native and editable.
  - `"dots"`: small dot terminators (1/3 of the text height, inside), no extension lines.
  - `"classic"`: `dim_arrow` terminators (e.g. `"Tick"`) with full extension lines (offset ~0.4 and overshoot ~0.2
    text heights). Heavier on presentation boards.
- **Text size:** 2 % of the largest drawing **of each job** (same in every view of one model; a small model in the
  same file as a big one gets its own, smaller style `TD Dims <h>`).
- **Overall only by default** (width below, height on the left); chained partials with `chain=True`.
- **Chained (optional):** level 1 (4.5 text heights from the drawing) with partials; level 2 (2.6 heights further) with the overall.
- **Intermediate points:** taken from straight horizontal (for heights) or vertical (for widths) lines at least 20 %
  of the other side long, merged, no segments under 0.8 % of the largest side; more than 10 per axis -> overall only.
- **Diameter:** `diam={(job, view, "w"): True}` prefixes a diameter sign. Not auto-detected.
- `override={(job, view, "w"|"h"): "text"}` replaces the overall text without touching the drawing.
- Non-isometric views only.

## Layout
- Rows = jobs (each model or configuration); columns = views in the requested order (isometric, front, top, side).
- Equal frames: largest drawing side (with dimensions) x (1 + 2 x 7 %), rounded up to multiples of 50 mm (scaled to
  file units), with a 20 % gap. Each frame is centered on its drawing.
- Frames are named `TD_Print_<job>_<view>` on `Print Frames`.

## Manual touches
- **Lines:** users sometimes swap individual curves between `Outline` and `Lines` by hand; leave that fine hierarchy to them.
- **Tones:** if a face should read differently (e.g. a thin edge seen almost edge-on), fix that face with
  `set_face_tone` so it stays consistent in every view, instead of recoloring one hatch in one view.
