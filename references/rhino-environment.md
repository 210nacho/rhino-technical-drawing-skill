# Rhino environment notes

## Scripting and the log point
- Script execution through MCP (IronPython / Python in Rhino 8) usually **returns no stdout**. The module therefore
  writes its log to a temporary point:
  1. Each public function ends by adding a point named `TD_LOG`, storing `" | ".join(log)` in its user text `log` and selecting it.
  2. Get the selected object id (e.g. `rhino_get_selected_objects`).
  3. Read its details (e.g. `rhino_get_object_details`) -> `user_text.log`.
  4. Delete the point when done. The module also deletes leftover `TD_LOG` points at the start of every call.
- If a call fails before writing the log, the error and a short traceback are written to the same log (`ERR ...`).
- The point is placed on the layer of a visible object, because a point on a hidden layer can't be selected.
- Keep scripts ASCII where possible and start them with `# -*- coding: utf-8 -*-`; IronPython can choke on accents
  inside plain strings.
- If a Rhino MCP tool shows up as "not loaded" or under a slightly different name, search for it in the tool list
  (e.g. "rhino execute script", "rhino get object details") before using it.

## Loading the module
- Always load by absolute path with `imp.load_source("rhino_technical_drawing", path)`. A different file with the
  same module name somewhere on `sys.path` would otherwise shadow it and the call fails with an obscure error.
- After loading, `td.VERSION` must match the `VERSION` in `scripts/technical_drawing.py`.

## Objects
- `rs.AllObjects()` includes **hidden** objects. Users often "isolate" by hiding everything else: filter with
  `not rs.IsObjectHidden(o)`.
- Useful `rs.ObjectType` values: curve 4, hatch 65536, block instance 4096. For dimensions check
  `"Dimension" in geometry.GetType().Name` instead of a number.
- Layer tools in some MCP servers can't re-parent layers. To move a layer, recreate it under the new parent and delete
  the old one only if it's empty and the user agrees.

## Blocks
- Models are often block instances. Editing the definition changes every instance.
- Edit with `sc.doc.InstanceDefinitions.ModifyGeometry(idef.Index, [geom], [attrs])`; save a copy first with
  `InstanceDefinitions.Add("<name>_original", ..., Point3d.Origin, [geom], [attrs])`.
- To get the 3D geometry of an instance with its transforms, walk `InstanceDefinition.GetObjects()` applying
  `InstanceXform` (recursively for nested blocks). The module does this for the fills.

## Booleans
- Check the resulting volume. A cutter with inward normals (`SolidOrientation == Inward`, negative volume) gives the
  opposite result; fix it with `Flip()`.

## Hatches
- `rg.Hatch.Create(curves, patternIndex, 0.0, 1.0, tol)` with the `Solid` pattern (`doc.HatchPatterns.FindName("Solid")`).
- Set the layer with `ObjectAttributes.LayerIndex` (`doc.Layers.FindByFullPath(path, -1)`).
- Hatches draw behind curves by default.

## Dimensions
- `rs.AddAlignedDimension(p1, p2, point_on_dim_line, style_name)`: the third argument is a **point**, not a distance.
- Text different from the measured value: `rs.DimensionUserText(id, "1500")`; `"<>"` stands for the measured value.
- Styles: `doc.DimStyles.FindName(...)`, copy with `.Duplicate()`, add with `DimStyles.Add(copy, False)`, change with
  `DimStyles.Modify(copy, style.Id, False)`. Dimensions inherit style changes.
- Text position enum: `DimensionStyle.TextLocation` = `AboveDimLine`, `InDimLine`, `BelowDimLine`.
- Verified in Rhino 8: `DecimalSeparator`, `ExtensionLineOffset`, `ExtensionLineExtension`, `TextGap` and
  `DimTextLocation` can be set. Trailing zeros: `ZeroSuppress = DimensionStyle.ZeroSuppression.SuppressTrailing`
  (`SuppressLengthTrailingZeros` / `SuppressZeros` don't exist). `Geometry.PlainText` of an existing dimension does not
  refresh when the style changes: rebuild the dimension.
- With `redo=True` never reuse ids of deleted dimensions: collect the curve list before deleting.

## Problems already solved (don't debug them again)
- **Make2D copies the source objects' user text** to the curves it creates. That's why sources are always filtered with
  `is_source` (the `td_job` tag alone isn't enough).
- **Make2D by script:** `rs.Command("_-Make2D _Enter", False)` with the objects selected and the view in parallel
  projection. Set the view with `vp.ChangeToParallelProjection(True)`, `SetCameraLocation`, `SetCameraDirection`, and
  the up vector with `ViewportInfo(vp).SetCameraUp(...)` + `vp.SetViewProjection(info, False)`. Save/restore with
  `vp.PushViewProjection()` / `vp.PopViewProjection()`. New curves are found by diffing object ids before/after.
- **Outer outline:** `CreateBooleanRegions(..., combine=True)` returns **one region per separate island**: loop over all
  of them (`RegionCurves(i)`) and keep the loops with the same orientation as the largest one. Taking region 0 only
  fails on drawings with separate parts.
- **Outline vs. moving whole curves:** many Make2D curves overlap the contour only along part of their length. Moving
  whole curves to the thick layer thickens interior segments and leaves parts of the contour thin. The fix is to build
  new curves from the outer loops (the scripted equivalent of `CurveBoolean`), tag them `td_perim` and leave every
  original on `Lines`.
- **Depth queries:** `fills` measures depth with `Intersection.MeshRay` on each face's mesh moved into view space
  (z towards the camera). It is fast and reliable; an older brep ray approach (`RayShoot` + `ClosestPoint`) missed
  faces often.
- **Make2D copies user text:** the curves Make2D creates inherit the source object's name and user text (`td_job`,
  `td_faces`, any user key). `make2d` strips the skill's keys from them; when searching for source objects by name,
  always filter with `is_source`.
- **Projected arcs:** transforming an `ArcCurve` with a projection keeps a circle; convert to NURBS first.
- **Gradient hatches:** Rhino 8 displays `ColorGradient` fills correctly only with at most 8 stops and stops exactly at
  0 and 1 (the stored data is fine either way, only the display breaks).
- **Thick curves in pieces:** an outline split into collinear segments shows tiny white notches at the joints (each
  segment is drawn with butt ends); `lines` simplifies every outline (`Curve.Simplify`) so it is one clean curve.
- **Screenshots for checking line weights:** with Print Display on, `CaptureToBitmap(Size)` scales line widths with
  the bitmap height; a short, wide capture makes thick lines look thin. Compare captures of the same size only.
  `_-PrintDisplay _Enter` toggles the state; use `_-PrintDisplay _State=_On _Enter`.
- **Empty regions:** `CreateBooleanRegions` can return `None` or a region with no curves on very detailed models; the
  module checks both before indexing.
- **Files in cloud-sync cache folders:** save auxiliary files (textures, exports) in a normal folder, not next to the `.3dm`.
- **Document units:** tolerances (0.05 mm), minimum area (4 mm2), 2D/3D match tolerance (2 mm) and frame rounding
  (50 mm) are scaled with `Rhino.RhinoMath.UnitScale(Rhino.UnitSystem.Millimeters, sc.doc.ModelUnitSystem)`.
- **Old frames:** only objects named `TD_Print_*` on the frames layer are touched; other frames in the file are left alone.

## Performance
- Make2D on detailed models can produce more than 1000 curves per view and take ~35 s per view; the MCP tool timeout
  can be shorter than that. Run step by step and poll for the log point instead of retrying.

## Dimension API notes (v2)
- `LinearDimension.TextPosition` is measured in the dimension's own `dim.Plane` (its origin moves to the first
  definition point), not in the plane passed to `Create`: convert with `dim.Plane.ClosestParameter`.
- `ObjectTable.AddOrdinateDimension` needs more arguments in IronPython; `sc.doc.Objects.Add(dim, attributes)` works.
- `DimensionStyle.CenterMarkStyle` is the enum; the settable property is `CenterMarkType`.
- `BrepFace.NormalAt` already follows the face orientation (no need to flip by `OrientationIsReversed`).
- Exploding a dimension (`Dimension.Explode()`) gives its lines and a `TextEntity`: that is how the clash check
  gets the text rectangle.
