---
name: rhino-technical-drawing
description: "Turns 3D models in Rhino into clean technical drawings with Make2D: thick outer outline and thin inner lines, fills in three tones where every 3D face keeps the same tone in every view (top light, front medium, sides dark, gradients on curved faces that turn), any base color, thin gray dimensions on orthographic views and equal-size white print frames that keep the scale on export. Use it whenever someone asks for isometric views, elevations, plans, sections-style line drawings, hatches/fills, dimensions or drawings for presentation boards from a Rhino model, even if they don't mention Make2D."
---

# Technical drawings in Rhino

Converts Rhino 3D models (blocks, polysurfaces, extrusions, surfaces) into presentation-ready technical drawings:
Make2D views, a joined thick outer outline, fills in three tones decided ONCE per 3D face (so a face looks the same in
every view), thin gray dimensions on non-isometric views, and one identical white frame per drawing so every view
exports at the same scale.

The defaults below are the skill's house style. Any explicit instruction from the user wins.

## Requirements

- Rhino 8 with an MCP server that can **run Python in Rhino** and **read selected objects / object user text**
  (for example tools named `rhino_execute_script`, `rhino_get_selected_objects`, `rhino_get_object_details`).
  Script execution must be enabled in that server.
- All the logic lives in `scripts/technical_drawing.py` (version in `VERSION`). Never paste the module into a script:
  load it from this skill's folder (see "Running the module").

## Principles

- **Confirm before big changes and never delete user geometry.** Prefer hiding to deleting. Use `td.clean()` only
  with explicit approval, and it only removes objects the skill tagged.
- **Respect manual edits.** Users often retouch fill tones or dimensions by hand; their edits are the truth. Never run
  `fills(redo=True)` or `dimensions(redo=True)` globally after manual edits: check what changed and limit the redo to
  that view (`only=["top"]`). For a face that should always have another tone, prefer `set_face_tone` (it survives
  every redo) over recoloring hatches.
- **You cannot see the viewport.** Verify with the counts, layers and bounding boxes in the log, and always ask the
  user for a visual check at the end.
- **Iterate, don't restart.** Keep the style consistent across drawings and build on what exists unless the 3D
  geometry changed.

## What always happens (unless the user says otherwise)

- **Layers:** the module creates its own layers under one parent so they never mix with the user's layers:
  `Technical Drawing::Outline`, `::Lines`, `::Dimensions`, `::Print Frames`, `::Fills::Light/Medium/Dark/Gradient`.
  Don't create them by hand. If a layer already exists, its color and weight are kept (the user may have tuned them).
- **Line weights:** new joined outer-outline curves on `Outline` (tagged `td_perim`); every original Make2D curve on `Lines`.
  The thick outline also goes around **openings you can see through** (a window frame, a ring, an open tube, a slot in
  a backrest): every closed area of the drawing with no geometry behind it (checked against the 3D model) is
  background, so its edge is a silhouette. Recesses and holes you can't see through stay thin.
- **Fills, one fixed tone per 3D face** (the same face has the same tone in every view):
  - **top** (faces looking up or down, +-Z) -> `Light`
  - **front** (the faces seen in the Front view, +-Y) -> `Medium`
  - **sides** (left and right, +-X) -> `Dark`
  - **curved faces that turn from one orientation into another** (cylinders, fillets, hole walls) -> a linear
    **gradient** between those tones on `Gradient`. A gently curved face that stays inside one orientation keeps a
    single solid tone.
  - Axes are the **block's own axes** for block instances (a block rotated 30 degrees keeps its tones) and world
    axes for loose objects.
  - Default tones are neutral grays with even perceptual steps (CIELAB L* 91 / 79 / 67 -> 229 / 196 / 163). Any base
    color works (`set_fill_color`), keeping the same three lightness levels.
- **Dimensions:** thin, gray, a short bar across each end (the dimension reads like an H with short legs), no
  arrows, text inside the dimension line, overall width (below) and height (left) only, on non-isometric views.
  Isometric views never get dimensions. Other ends: `STYLE["dim_ends"] = "dots"` or `"classic"`.
- **Print frames:** `TD_Print_<job>_<view>` on `Print Frames`, all the same size, each centered on its drawing. When
  frames already exist, only the missing ones are added (same size, in free space below); if new drawings don't fit
  that size the log warns, and `print_frames(redo=True)` (ask first: it re-lays out every drawing) equalizes them.
- **Placement:** drawings are laid out below the source model AND below anything already lying under it in the band
  they will use (earlier drawings, their frames, other geometry), so they never land on existing objects.
- **By layer + Print Display:** at the end of every step, color, plot color, plot weight and linetype of everything the
  skill created are set to *By Layer* (Make2D leaves object-level colors), and Rhino's Print Display is turned on so
  line weights show as they will print (`STYLE["print_display"]`).

## Start: three quick questions

Before drawing, ask **one grouped question** (a single message, or one multiple-choice prompt if your environment
has a question tool) covering only what the user hasn't already said:
1. **Views:** which ones? Offer `iso_SE + front + top + right` (recommended), or let them pick from
   isometric SE/SW/NE/NW, front, back, top, right, left.
2. **Fills (hatches):** with or without? (Recommended: with.)
3. **Dimensions (overall width and height on non-isometric views):** with or without? (Recommended: with.)

Skip any question the request already answers ("lines only", "front and top with dimensions"...). If the user says
"you choose" / "defaults", use the recommended answers without asking again. Print frames are always made unless the
user says otherwise; don't ask about them.

## Quick term mapping

Interpret casual wording without asking (users may write in any language):
- **Views:** plan / top / "planta" -> `top` | front / elevation / "frontal" -> `front` | back / rear -> `back` |
  right side -> `right` | left side -> `left` | "iso" with no direction -> `iso_SE`.
- **Options:** "no hatch" / "lines only" -> `with_fills=False` | "no dimensions" -> `with_dimensions=False` |
  "no frames" -> `with_frames=False` | "chained dimensions" -> `chain=True`.
- **Colors:** "in blue" / "red tones" / a color name or RGB -> `set_fill_color((r, g, b))` then `fills(redo=True)` |
  "stronger / more saturated colors" -> add `lightness=(85, 70, 55)` | "back to gray" -> `set_fill_color(None)`.
- **Face tone fixes:** "this face should be front / darker / lighter" -> fix it in the analysis preview with
  `set_face_tone` (see "Flow").

## What gets drawn

- **Input:** the selection; with nothing selected, every visible 3D object (blocks, breps, extrusions, surfaces, meshes).
- **Jobs:** everything selected is **one job** by default (`job_name="A"`). If there are clearly separate groups and
  it's unclear whether they are different variants, ask before splitting them (`job_gap=<distance>`).
- **Tags:** source objects get user text `td_job="<job>"` and `td_faces` (the tone of each face, written by
  `analyze`; manual fixes in `td_faces_fix`); everything the skill creates gets `td_drawing="<job>|<view>"`.
- **Overlapping solids:** if two objects overlap (e.g. a rail modeled running through the legs), Make2D draws the
  hidden part's edges across the other piece, leaving stray lines. When the user points out "lines that shouldn't be
  there", check for overlapping or coplanar pieces first; suggest trimming the pieces so they only touch, or a
  boolean union, and never edit their model without asking.
- **Edge cases:** open surfaces are filled from both sides (no back-face culling). Meshes are projected as lines but
  skipped by the fills ("unsupported" in the log); SubD is converted to a brep for the fills when possible.
- **Hidden internal parts** (a motor inside a housing, screws inside a body, gears behind a cover): the fill order
  can't always be resolved for parts that are completely hidden, and a hidden part's fill may show on top. Before
  drawing an assembly with internal parts, suggest hiding them (only what you see from outside matters for a
  presentation drawing). If the fills log shows many `cycles` (more than ~10 in a view), tell the user and suggest
  hiding the internal parts and running `fills(redo=True)` for that view.
- **Rotated block instances:** tones follow the BLOCK's own axes. A block imported from STEP and then rotated keeps
  its original "front"; if that doesn't match how the object should read, explode it (or fix the orientation inside
  the block definition) before drawing.
- **Loose objects that are rotated** (not blocks): their tones follow world axes, so a rotated piece can get mixed
  tones. Suggest turning it into a block (its axes then define top / front / sides) or fix faces by hand.

## Views

Keys: `iso_SE`, `iso_SW`, `iso_NE`, `iso_NW`, `front` (looking from -Y), `back`, `right`, `left`, `top`.
- Views come from the start questions (default `["iso_SE", "front", "top", "right"]`).
- Layout: one row per job, columns in the requested order (default: isometric, front, top, side).
- If the user already made views by hand, run `td.label()` to list them, then tag them with `(index, job, view)`.

## Running the module

`<skill_dir>` is the absolute path of this skill's folder (the folder that contains this SKILL.md). Every script
sent to Rhino starts by loading the module by path; this avoids clashes with other modules on `sys.path`:

```python
import imp
td = imp.load_source("rhino_technical_drawing", r"<skill_dir>\scripts\technical_drawing.py")
td.run_all(["iso_SE", "front", "top", "right"], job_name="A")
```

If `imp` is missing (newer CPython), use
`importlib.util.spec_from_file_location` + `module_from_spec` + `spec.loader.exec_module` with the same path.

### API (`VERSION = "2.2"`)
- `td.analyze(preview=True)`: classifies every face of the selection (or every visible 3D object) once and stores it
  in `td_faces`. With `preview=True` it hides the sources and shows colored face copies on
  `Technical Drawing::Analysis Preview` as a **classification map** (blue = top, green = front, purple = sides,
  orange = gradient; real grays are not used because Rhino's shading makes them look alike).
- `td.set_face_tone(tone)`: forces `"top"`, `"front"`, `"side"` or `"grad"` on the faces **selected in the preview**
  (`None` = back to automatic). Stored in `td_faces_fix`, which always wins over the analysis.
- `td.preview_off()`: removes the preview and shows the sources again (make2d and fills also do it automatically).
- `td.run_all(views, job_name="A", job_gap=None, with_fills=True, with_dimensions=True, with_frames=True, override=None, chain=False, diam=None)`:
  full pipeline (layers -> make2d -> lines -> fills -> dimensions -> print_frames). Faces never analyzed are classified on the fly.
- `td.make2d(views, job_name="A", job_gap=None, gap_frac=0.25)`: projects the views and restores the camera.
- `td.lines(cluster_tol=None, only=None, holes=False)`: joined outline on `Outline` (outer contour + see-through
  openings), every curve on `Lines`. `holes=True` also thickens every inner loop, see-through or not. The log shows
  `see_through_openings=<n>` (or `no model match` when the drawing has no 3D source, e.g. drawings registered by hand).
- `td.fills(redo=False, match_tol=None, only=None)`: one hatch per visible face with its stored tone. Planar faces use
  their exact projected edges; curved faces use the outline of their camera-facing mesh. Where faces overlap, the real
  depth of both is measured at a point of the overlap and hatches are drawn back to front (negative draw order, always
  below the lines). Hidden parts stay as hatches underneath the front ones (invisible in Rhino and PDF; visible as
  stacked fills if opened in Illustrator). Stops if the drawing and the model don't line up (2D/3D mismatch above tolerance).
- `td.set_fill_color(base=None, lightness=None)`: recolors the fill layers from one base color (`None` = grays),
  keeping its hue and using the lightness levels (default L* 91 / 79 / 67, the soft look; `(85, 70, 55)` gives
  stronger colors). Solid fills follow at once; run `fills(redo=True)` to rebuild the gradients (their colors are
  stored in the hatch).
- `td.dimensions(text_frac=None, off_mult=None, redo=False, override=None, chain=False, diam=None)`:
  - `override={(job, view, "w"|"h"): "1500"}` replaces the overall dimension text.
  - `diam={(job, view, "w"|"h"): True}` prefixes the overall dimension with a diameter sign (not auto-detected).
  - `chain=True` adds a first level of chained partial dimensions.
- `td.print_frames(margin_frac=None, gap_frac=None, round_to=None, redo=False)`: equal frames centered on each drawing
  (dimensions included), arranged as a grid.
- `td.label(mapping=None, cluster_tol=None, source_job=None)`: without `mapping`, lists untagged drawings with an index;
  with `mapping=[(0, "A", "iso_SE"), ...]`, tags curves, fills and dimensions inside each drawing.
- `td.clean(job=None, what=("curve", "hatch", "dim"), frames=False, unmark=True)`: deletes only skill-tagged objects (ask first).
- `td.ensure_layers()`: creates the skill layers if missing (every step already does it).

### Changing the style
Colors, layer names, plot weights, decimal separator, dimension sizes and frame margins live in the `STYLE` block at
the top of `scripts/technical_drawing.py`. Edit it there (and bump `VERSION`) when a user wants a different look
for good; for one-off changes use the function arguments.

### References (read only when needed)
- `references/rhino-environment.md`: read **only** if loading fails, a Rhino call errors, objects are hidden, blocks
  are involved or you need to debug the log point.
- `references/style.md`: read **only** for the exact colors, how the fill tones and gradients are computed, the
  dimension style details or the layout of the frames.

## Heavy models (>500 curves per view) and errors

- **Timeouts:** run step by step (`td.make2d(...)`, then `td.lines(only=[v])`, `td.fills(only=[v])`). Reference
  times: a chair with ~40 parts takes about 1 minute for 4 views; a detailed product (a digital caliper, ~1000 faces
  per view) about 6 minutes, most of it Rhino's own Make2D. The depth ordering in `fills` compares every pair of
  overlapping faces, so very dense views are the slowest part. If a call returns
  "Failed to reach Rhino", **don't retry right away**: Rhino keeps working in the background. Poll the selected objects
  until the `TD_LOG` point appears.
- **Interrupted steps:** rerun only the affected view with `redo=True, only=[view]`.

## Flow and wrap-up

1. **Ask the three start questions** (views, fills, dimensions), skipping what the user already said.
2. **New model or new pieces, with fills:** run `td.analyze()` and ask the user to check the classification map. If a
   face is wrong, have them select it in the preview (or select it yourself if they name it) and run
   `td.set_face_tone("front")` etc. Skip this step if the user is in a hurry: `run_all` classifies on the fly.
3. Run `td.run_all(views, with_fills=..., with_dimensions=...)` with the answers (or step by step for dense models).
   It removes the preview by itself.
4. Read the log: get the selected object (the `TD_LOG` point), read its user text `log`, then delete the point.
5. Reply in the user's language, short (4-5 lines max): views and counts created, assumptions made (units, skipped
   parts, gradients) and ask for a visual check, especially fill tones and dimension placement.
