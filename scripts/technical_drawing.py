# -*- coding: utf-8 -*-
# technical_drawing: helper module for the rhino-technical-drawing skill (Rhino 8, IronPython or Python 3).
# ASCII only on purpose (IronPython is picky about encodings).
#
# Load it straight from the skill folder (no install step):
#   import imp
#   td = imp.load_source("rhino_technical_drawing", r"<skill folder>\scripts\technical_drawing.py")
#   td.run_all(["iso_SE", "front", "top", "right"])
#
# Every public function writes its log to the user text "log" of a temporary point named LOG_POINT
# and selects it, because Rhino script execution does not return stdout.
import math, time
import System
import System.Drawing as sd
import rhinoscriptsyntax as rs
import scriptcontext as sc
import Rhino
import Rhino.Geometry as rg
import Rhino.DocObjects as rdo

VERSION = "2.2"

# ============================ STYLE (edit this block to change the look) ============================
# All layers live under one parent layer so they never mix with the user's own layers.
# Colors are RGB, plot weights in mm. Distances in mm are scaled to the document units automatically.
STYLE = {
    "root_layer": "Technical Drawing",
    "layers": {
        # key:        (sub-layer name,  RGB,             plot weight)
        "outline":    ("Outline",       (0, 0, 0),       0.40),   # joined outer silhouette (thick)
        "lines":      ("Lines",         (0, 0, 0),       0.13),   # every Make2D curve (thin)
        "dims":       ("Dimensions",    (120, 120, 120), 0.13),   # dimensions (thin, gray)
        "frames":     ("Print Frames",  (255, 255, 255), 0.13),   # equal-size white frames for export
        # The RGB of the four fill layers is ignored: it is derived from fill_color + fill_lightness below.
        "fill_light": ("Fills::Light",  None, None),   # TOP faces (looking up or down, +-Z)
        "fill_mid":   ("Fills::Medium", None, None),   # FRONT faces (the ones seen in the Front view, +-Y)
        "fill_dark":  ("Fills::Dark",   None, None),   # SIDE faces (left and right, +-X)
        "fill_grad":  ("Fills::Gradient", None, None), # curved faces that turn from one orientation to another
    },
    # Fill tones: ONE base color, three lightness levels with even perceptual steps (CIELAB L*, 0 = black, 100 = white).
    # None = neutral grays. Any color works, e.g. (200, 60, 60) red or (60, 110, 200) blue: the hue and saturation are
    # kept and only the lightness changes (colors that cannot be that light/dark on screen are desaturated to fit).
    # Change it on an existing file with set_fill_color(), then fills(redo=True) to refresh the gradients.
    "fill_color": None,
    "fill_lightness": (91, 79, 67),  # light (top) / medium (front) / dark (sides)
    "hatch_pattern": "Solid",
    # Face analysis (analyze): every face gets ONE fixed tone, the same in every view.
    # Axes are the block's own axes for block instances, world axes for loose objects.
    "face_samples": 5,               # normals sampled on an N x N grid per face
    "preview_layer": ("Analysis Preview", (128, 128, 128)),  # temporary colored copy made by analyze()
    # Preview colors are a CLASSIFICATION MAP, not the final grays: Rhino's shaded lighting distorts grays
    # so much that the three tones look alike. The real grays show up in the 2D fills.
    "preview_rgb": {"top": (90, 170, 230), "front": (110, 190, 110), "side": (170, 110, 200), "grad": (235, 140, 50)},
    # Dimensions
    "dim_style_prefix": "TD Dims",   # a dimension style "<prefix> <text height>" is created per drawing set
    "dim_base_style": "Millimeter Architectural",  # copied as a base if it exists, else the current style
    "dim_text_frac": 0.02,           # text height = 2 % of the largest drawing
    "dim_offset_mult": 4.5,          # first dimension line at 4.5 text heights from the drawing
    "dim_decimal_separator": ".",    # use "," for comma decimals
    "dim_decimals": 1,
    # Dimension ends:
    #   "bars"    = a short bar across each end of the dimension line, no arrows: the dimension reads like an H
    #               with short legs (default). Built with Rhino's fixed-length extension lines, so it stays a
    #               native, editable dimension.
    #   "dots"    = small dot terminators, no extension lines.
    #   "classic" = dim_arrow terminators + full extension lines down to the object.
    "dim_ends": "bars",
    "dim_bar_frac": 0.5,             # "bars": each bar sticks out this many text heights on EACH side of the line
    "dim_arrow": "Dot",              # "dots"/"classic": Rhino ArrowType name: Dot, Tick, SolidTriangle, OpenArrow...
    "dim_arrow_frac": 1.0 / 3.0,     # "dots"/"classic": terminator size relative to the text height
    # Print frames
    "frame_margin_frac": 0.07,       # margin around the largest drawing
    "frame_gap_frac": 0.20,          # gap between frames
    "frame_round_mm": 50.0,          # frame side rounded up to multiples of this
    # Display
    "print_display": True,           # turn on Rhino's Print Display after every step (shows real line weights)
}
# =====================================================================================================

TAG = "td_drawing"          # user text on everything the skill creates: "<job>|<view>"
JOB_TAG = "td_job"          # user text on the 3D source objects: "<job>"
PERIM_TAG = "td_perim"      # user text on the outline curves created by lines()
FRAME_PREFIX = "TD_Print_"  # object name of print frames: TD_Print_<job>_<view>
LOG_POINT = "TD_LOG"
ONLY_VISIBLE = True

VIEWS = {
    "iso_SE": ((-1, 1, -1), (0, 0, 1)), "iso_SW": ((1, 1, -1), (0, 0, 1)),
    "iso_NE": ((-1, -1, -1), (0, 0, 1)), "iso_NW": ((1, -1, -1), (0, 0, 1)),
    "front": ((0, 1, 0), (0, 0, 1)), "back": ((0, -1, 0), (0, 0, 1)),
    "right": ((-1, 0, 0), (0, 0, 1)), "left": ((1, 0, 0), (0, 0, 1)),
    "top": ((0, 0, -1), (0, 1, 0)),
}
VIEW_ORDER = ["iso_SE", "iso_SW", "iso_NE", "iso_NW", "front", "top", "right", "left", "back"]
FACE_TAG = "td_faces"            # user text on 3D sources: "sub:face=tone;..." written by analyze()
FACE_FIX_TAG = "td_faces_fix"    # optional manual overrides, same format, always wins over the analysis
FACE_SIG_TAG = "td_faces_sig"    # face layout signature at analysis time (detects edited geometry)
PREVIEW_TAG = "td_preview"       # user text on preview copies: id of their source object
PREVIEW_FACE_TAG = "td_face"     # user text on preview copies: "sub:face" of the face they show
HIDDEN_TAG = "td_hidden_by_preview"
FACE_TONES = ("top", "front", "side", "grad")
FACE_TONE_KEYS = {"top": "fill_light", "front": "fill_mid", "side": "fill_dark", "grad": "fill_grad"}
try:
    DIAMETER_SIGN = unichr(216)   # IronPython 2
except NameError:
    DIAMETER_SIGN = chr(216)      # Python 3

LOG = []
def log(m): LOG.append(str(m))

def layer_path(key):
    return STYLE["root_layer"] + "::" + STYLE["layers"][key][0]

def _start():
    del LOG[:]
    for o in [o for o in (rs.AllObjects() or []) if rs.ObjectName(o) == LOG_POINT]:
        rs.DeleteObject(o)

def _by_layer(ids=None):
    """Force color, plot color, plot weight and linetype of skill objects to come from their layer
    (Make2D and hatch creation can leave object-level overrides). ids=None -> every tagged object."""
    if ids is None:
        ids = [o for o in (rs.AllObjects() or []) if rs.GetUserText(o, TAG)]
        ids += [o for o in (rs.ObjectsByLayer(layer_path("frames")) or []) if (rs.ObjectName(o) or "").startswith(FRAME_PREFIX)]
    n = 0
    for o in ids:
        ro = sc.doc.Objects.FindId(o)
        if ro is None: continue
        a = ro.Attributes.Duplicate()
        if (a.ColorSource == rdo.ObjectColorSource.ColorFromLayer and a.PlotColorSource == rdo.ObjectPlotColorSource.PlotColorFromLayer
                and a.PlotWeightSource == rdo.ObjectPlotWeightSource.PlotWeightFromLayer and a.LinetypeSource == rdo.ObjectLinetypeSource.LinetypeFromLayer):
            continue
        a.ColorSource = rdo.ObjectColorSource.ColorFromLayer
        a.PlotColorSource = rdo.ObjectPlotColorSource.PlotColorFromLayer
        a.PlotWeightSource = rdo.ObjectPlotWeightSource.PlotWeightFromLayer
        a.LinetypeSource = rdo.ObjectLinetypeSource.LinetypeFromLayer
        sc.doc.Objects.ModifyAttributes(o, a, True); n += 1
    if n: log("by_layer fixed=%d" % n)

def _print_display_on():
    if STYLE.get("print_display"):
        try:
            rs.Command("_-PrintDisplay _State=_On _Enter", False)
        except Exception as e:
            log("print display: %s" % e)

def _finish():
    """Leave the log on a temporary point on a visible layer (read it with get_selected_objects + get_object_details)."""
    try:
        _by_layer()
    except Exception as e:
        log("by_layer: %s" % e)
    _print_display_on()
    vis =[o for o in (rs.AllObjects() or []) if not rs.IsObjectHidden(o)]
    pt = rs.AddPoint((0, 0, 0)); rs.ObjectName(pt, LOG_POINT)
    if vis: rs.ObjectLayer(pt, rs.ObjectLayer(vis[0]))
    rs.SetUserText(pt, "log", " | ".join(LOG)); rs.UnselectAllObjects(); rs.SelectObject(pt)

def _mm_scale():
    """Factor that converts millimeters to the current document units."""
    try:
        us = sc.doc.ModelUnitSystem
        if us in (Rhino.UnitSystem.Unset, getattr(Rhino.UnitSystem, "None", None)):
            return 1.0
        s = Rhino.RhinoMath.UnitScale(Rhino.UnitSystem.Millimeters, us)
        return s if s and s > 0 else 1.0
    except Exception:
        return 1.0

def _unit(v):
    L = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return rg.Vector3d(v[0] / L, v[1] / L, v[2] / L)

def frame(view):
    """(right, up, view z axis, camera direction) in world coordinates."""
    d, u0 = VIEWS[view]
    d = _unit(d); u0 = _unit(u0)
    right = rg.Vector3d.CrossProduct(d, u0); right.Unitize()
    up = rg.Vector3d.CrossProduct(right, d); up.Unitize()
    zax = rg.Vector3d.CrossProduct(right, up); zax.Unitize()
    return right, up, zax, d

def gname(o): return sc.doc.Objects.FindId(o).Geometry.GetType().Name

def is_source(o):
    n = gname(o)
    return (n in ("Brep", "Extrusion", "InstanceReferenceGeometry", "Mesh", "SubD", "NurbsSurface", "PlaneSurface")
            and rs.GetUserText(o, TAG) is None and rs.GetUserText(o, PREVIEW_TAG) is None)

def bbox(ids):
    pts = []
    for o in ids:
        b = rs.BoundingBox(o)
        if b: pts += [b[0], b[6]]
    if not pts: return None
    return (min(p.X for p in pts), min(p.Y for p in pts), max(p.X for p in pts), max(p.Y for p in pts))

def tagged():
    res = {}
    for o in (rs.AllObjects() or []):
        t = rs.GetUserText(o, TAG)
        if not t or "|" not in t: continue
        if ONLY_VISIBLE and rs.IsObjectHidden(o): continue
        job, view = t.split("|", 1)
        res.setdefault((job, view), []).append(o)
    return res

def kind_of(o):
    if rs.IsCurve(o): return "curve"
    if rs.ObjectType(o) == 65536: return "hatch"
    if "Dimension" in gname(o): return "dim"
    return "other"

def _ensure_layer(full_path, rgb, plot_weight=None):
    if sc.doc.Layers.FindByFullPath(full_path, -1) >= 0:
        return False
    parts = full_path.split("::")
    parent_id = System.Guid.Empty
    cur_path = ""
    for i, part in enumerate(parts):
        cur_path = part if i == 0 else (cur_path + "::" + part)
        found = sc.doc.Layers.FindByFullPath(cur_path, -1)
        if found >= 0:
            parent_id = sc.doc.Layers[found].Id
        else:
            layer = rdo.Layer()
            layer.Name = part
            if parent_id != System.Guid.Empty:
                layer.ParentLayerId = parent_id
            if i == len(parts) - 1:
                layer.Color = sd.Color.FromArgb(rgb[0], rgb[1], rgb[2])
                if plot_weight is not None:
                    layer.PlotWeight = plot_weight
            new_idx = sc.doc.Layers.Add(layer)
            parent_id = sc.doc.Layers[new_idx].Id
    return True

# ---- fill colors: one base color, even lightness steps in CIELAB ----

def _srgb_to_lab(rgb):
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = [lin(c) for c in rgb]
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = (0.2126 * r + 0.7152 * g + 0.0722 * b)
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    f = lambda t: t ** (1.0 / 3.0) if t > 0.008856 else 7.787 * t + 16.0 / 116.0
    fx, fy, fz = f(x), f(y), f(z)
    return (116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz))

def _lab_to_srgb(lab):
    """Returns (r, g, b) floats 0..255, possibly out of range (caller checks the gamut)."""
    L, a, b = lab
    fy = (L + 16.0) / 116.0; fx = fy + a / 500.0; fz = fy - b / 200.0
    inv = lambda t: t ** 3 if t ** 3 > 0.008856 else (t - 16.0 / 116.0) / 7.787
    x, y, z = inv(fx) * 0.95047, inv(fy), inv(fz) * 1.08883
    r = 3.2406 * x - 1.5372 * y - 0.4986 * z
    g = -0.9689 * x + 1.8758 * y + 0.0415 * z
    bl = 0.0557 * x - 0.2040 * y + 1.0570 * z
    def gam(c):
        c = c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4) if c > 0 else 0) - 0.055
        return c * 255.0
    return (gam(r), gam(g), gam(bl))

def _tone_rgb(base, L):
    """Color with the hue/saturation of `base` (None = gray) at lightness L*; desaturated just enough to fit sRGB."""
    if base is None:
        a = b = 0.0
    else:
        _, a, b = _srgb_to_lab(base)
    k_lo, k_hi = 0.0, 1.0
    def ok(k):
        c = _lab_to_srgb((L, a * k, b * k))
        return all(-0.5 <= v <= 255.5 for v in c)
    if not ok(1.0):
        for _ in range(20):
            km = (k_lo + k_hi) / 2.0
            if ok(km): k_lo = km
            else: k_hi = km
        k = k_lo
    else:
        k = 1.0
    return tuple(int(round(min(255, max(0, v)))) for v in _lab_to_srgb((L, a * k, b * k)))

def fill_rgbs(base=None, lightness=None):
    """{'fill_light': rgb, 'fill_mid': rgb, 'fill_dark': rgb, 'fill_grad': rgb} from a base color and L* levels."""
    base = STYLE["fill_color"] if base is None else base
    Ls = lightness or STYLE["fill_lightness"]
    res = {"fill_light": _tone_rgb(base, Ls[0]), "fill_mid": _tone_rgb(base, Ls[1]), "fill_dark": _tone_rgb(base, Ls[2])}
    res["fill_grad"] = res["fill_mid"]
    return res

def _layer_rgb(key):
    rgb = STYLE["layers"][key][1]
    if rgb is None and key in ("fill_light", "fill_mid", "fill_dark", "fill_grad"):
        rgb = fill_rgbs()[key]
    return rgb

def _ensure_layers():
    """Create the skill layers under STYLE['root_layer'] if missing. Existing ones keep the user's edits."""
    created = []
    for key in STYLE["layers"]:
        name, rgb, pw = STYLE["layers"][key]
        if _ensure_layer(layer_path(key), _layer_rgb(key), pw):
            created.append(layer_path(key))
    if created:
        log("layers_created=%s" % created)

def _set_fill_color(base, lightness):
    _ensure_layers()
    if lightness is not None: STYLE["fill_lightness"] = tuple(lightness)
    STYLE["fill_color"] = base
    cols = fill_rgbs(base, lightness)
    for key, rgb in cols.items():
        i = _layer_index(key)
        ly = sc.doc.Layers[i]
        ly.Color = sd.Color.FromArgb(rgb[0], rgb[1], rgb[2])
        ly.PlotColor = ly.Color
        sc.doc.Layers.Modify(ly, i, True)
    log("fill colors base=%s L*=%s -> light=%s medium=%s dark=%s (run fills(redo=True) to refresh gradients)" % (
        base, STYLE["fill_lightness"], cols["fill_light"], cols["fill_mid"], cols["fill_dark"]))
    sc.doc.Views.Redraw()

def _layer_index(key):
    i = sc.doc.Layers.FindByFullPath(layer_path(key), -1)
    if i < 0: raise Exception("missing layer " + layer_path(key))
    return i

def _cluster(boxes, tol):
    """boxes: [[x0, y0, x1, y1, [ids]]] -> merge boxes closer than tol."""
    merged = True
    while merged:
        merged = False; out = []
        for b in boxes:
            for c in out:
                if not (b[0] > c[2] + tol or b[2] < c[0] - tol or b[1] > c[3] + tol or b[3] < c[1] - tol):
                    c[0] = min(c[0], b[0]); c[1] = min(c[1], b[1]); c[2] = max(c[2], b[2]); c[3] = max(c[3], b[3]); c[4] = c[4] + b[4]; merged = True; break
            else:
                out.append([b[0], b[1], b[2], b[3], list(b[4])])
        boxes = out
    return boxes

# ============================ face analysis helpers ============================

def _as_brep(g):
    if isinstance(g, rg.Brep): return g.DuplicateBrep()
    if isinstance(g, rg.Extrusion): return g.ToBrep()
    if isinstance(g, rg.Surface): return rg.Brep.CreateFromSurface(g)
    if isinstance(g, rg.SubD):
        try: return g.ToBrep(rg.SubDToBrepOptions.Default)
        except Exception: return None
    return None   # meshes are not analyzed

def _pieces(o):
    """Breps of a source object expressed in the PIECE axes, plus the piece -> world transform.
    Block instance: piece axes = block axes (nested blocks are flattened into them). Loose object: world axes.
    Returns [(sub_index, brep or None, xform)]; sub_index is stable for the same object/definition."""
    ro = sc.doc.Objects.FindId(o)
    g = ro.Geometry
    items = []
    if isinstance(g, rg.InstanceReferenceGeometry):
        top = ro.InstanceXform
        def walk(idef, x):
            for sub in idef.GetObjects():
                sg = sub.Geometry
                if isinstance(sg, rg.InstanceReferenceGeometry):
                    walk(sc.doc.InstanceDefinitions.FindId(sg.ParentIdefId), x * sg.Xform)
                else:
                    items.append((sg, x))
        walk(ro.InstanceDefinition, rg.Transform.Identity)
    else:
        top = rg.Transform.Identity
        items = [(g, rg.Transform.Identity)]
    res = []
    tol = sc.doc.ModelAbsoluteTolerance
    for i, (sg, x) in enumerate(items):
        b = _as_brep(sg)
        if b is not None:
            b.Transform(x)
            # Coplanar neighbors (typical after a boolean union: the side of a seat and the side of a leg) become ONE
            # face, so they get one hatch and no hairline seam where Make2D draws no edge.
            try: b.MergeCoplanarFaces(tol)
            except Exception: pass
        res.append((i, b, top))
    return res

def _faces_sig(pieces):
    """Signature of the face layout of an object; when it changes, stored face tones are stale."""
    return ",".join("%d#%d" % (sub, b.Faces.Count) for sub, b, top in pieces if b is not None)

def _classify_face(face, n):
    """'top' / 'front' / 'side' by the dominant axis of the normal (sign ignored), or 'grad' when the
    face turns from one orientation into another (cylinders, fillets...). A gently curved face that stays
    inside one orientation keeps a single tone."""
    du, dv = face.Domain(0), face.Domain(1)
    kinds = set()
    pts = [((i + 0.5) / n, (j + 0.5) / n) for i in range(n) for j in range(n)] + [(0.5, 0.5)]
    for a, b in pts:
        u = du.ParameterAt(a); v = dv.ParameterAt(b)
        if face.IsPointOnFace(u, v) == rg.PointFaceRelation.Exterior: continue
        nv = face.NormalAt(u, v)
        if nv.IsZero: continue
        ax = [abs(nv.X), abs(nv.Y), abs(nv.Z)]
        kinds.add(("side", "front", "top")[ax.index(max(ax))])
    if not kinds:      # odd trims: fall back to the face center without the trim test
        nv = face.NormalAt(du.Mid, dv.Mid)
        ax = [abs(nv.X), abs(nv.Y), abs(nv.Z)]
        return ("side", "front", "top")[ax.index(max(ax))]
    return kinds.pop() if len(kinds) == 1 else "grad"

def _parse_faces(txt):
    res = {}
    for part in (txt or "").split(";"):
        if "=" not in part or ":" not in part: continue
        k, t = part.split("=", 1)
        s, f = k.split(":", 1)
        try:
            if t.strip() in FACE_TONES: res[(int(s), int(f))] = t.strip()
        except ValueError:
            pass
    return res

def face_tones(o):
    """{(sub, face): tone} stored by analyze() on a source object, with manual fixes applied."""
    d = _parse_faces(rs.GetUserText(o, FACE_TAG))
    d.update(_parse_faces(rs.GetUserText(o, FACE_FIX_TAG)))
    return d

def _preview_off():
    n = 0
    for o in [o for o in (rs.AllObjects() or []) if rs.GetUserText(o, PREVIEW_TAG)]:
        rs.DeleteObject(o); n += 1
    shown = 0
    es = rdo.ObjectEnumeratorSettings(); es.HiddenObjects = True; es.NormalObjects = False; es.LockedObjects = False
    for ro in sc.doc.Objects.GetObjectList(es):
        if ro.Attributes.GetUserString(HIDDEN_TAG):
            sc.doc.Objects.Show(ro, True); rs.SetUserText(ro.Id, HIDDEN_TAG, None); shown += 1
    li = sc.doc.Layers.FindByFullPath(STYLE["root_layer"] + "::" + STYLE["preview_layer"][0], -1)
    if li >= 0 and not sc.doc.Objects.FindByLayer(sc.doc.Layers[li]):
        sc.doc.Layers.Delete(li, True)
    if n or shown: log("preview removed: copies=%d sources_shown=%d" % (n, shown))

def _set_face_tone(tone):
    """Manual fix for the faces selected in the analysis preview: writes td_faces_fix on their source objects
    (tone=None removes the fix) and recolors those preview faces."""
    if tone is not None and tone not in FACE_TONES: raise Exception("tone must be one of %s or None" % (FACE_TONES,))
    sel = [o for o in (rs.SelectedObjects() or []) if rs.GetUserText(o, PREVIEW_TAG) and rs.GetUserText(o, PREVIEW_FACE_TAG)]
    if not sel: raise Exception("select faces of the analysis preview first (run analyze())")
    by_src = {}
    for o in sel: by_src.setdefault(rs.GetUserText(o, PREVIEW_TAG), []).append(o)
    for src, faces in by_src.items():
        sid = System.Guid(src)
        fixes = _parse_faces(rs.GetUserText(sid, FACE_FIX_TAG))
        auto = _parse_faces(rs.GetUserText(sid, FACE_TAG))
        for o in faces:
            s, f = [int(x) for x in rs.GetUserText(o, PREVIEW_FACE_TAG).split(":")]
            if tone is None: fixes.pop((s, f), None)
            else: fixes[(s, f)] = tone
            t = tone or auto.get((s, f), "front")
            c = STYLE["preview_rgb"][t]
            ro = sc.doc.Objects.FindId(o); a = ro.Attributes.Duplicate()
            a.ObjectColor = sd.Color.FromArgb(c[0], c[1], c[2]); a.PlotColor = a.ObjectColor
            sc.doc.Objects.ModifyAttributes(o, a, True)
        txt = ";".join("%d:%d=%s" % (k[0], k[1], v) for k, v in sorted(fixes.items()))
        rs.SetUserText(sid, FACE_FIX_TAG, txt or None)
        log("face fixes on %s: %s" % (rs.ObjectName(sid) or src[:8], txt or "none"))
    rs.UnselectAllObjects()
    sc.doc.Views.Redraw()

# ============================ steps ============================

def _analyze(preview):
    _ensure_layers()
    # sources: the selection (a selected preview copy stands for its source) or every visible 3D object
    sel = []
    for o in (rs.SelectedObjects() or []):
        p = rs.GetUserText(o, PREVIEW_TAG)
        if p:
            g = System.Guid(p)
            if g not in sel: sel.append(g)
        elif is_source(o):
            sel.append(o)
    _preview_off()
    if not sel:
        sel = [o for o in (rs.AllObjects() or []) if not rs.IsObjectHidden(o) and is_source(o)]
    if not sel: raise Exception("no 3D model selected or visible")
    n = int(STYLE["face_samples"])
    cols = dict((t, sd.Color.FromArgb(*STYLE["preview_rgb"][t])) for t in FACE_TONES)
    if preview:
        pname, prgb = STYLE["preview_layer"]
        ppath = STYLE["root_layer"] + "::" + pname
        _ensure_layer(ppath, prgb)
        pli = sc.doc.Layers.FindByFullPath(ppath, -1)
    total = dict((t, 0) for t in FACE_TONES); skipped = 0
    for o in sel:
        t0 = time.time()
        old_fix = _parse_faces(rs.GetUserText(o, FACE_FIX_TAG))
        parts = []; cnt = dict((t, 0) for t in FACE_TONES)
        pieces = _pieces(o)
        sig = _faces_sig(pieces)
        if old_fix and rs.GetUserText(o, FACE_SIG_TAG) not in (None, sig):
            log("WARNING %s: geometry changed since the manual face fixes were made; fixes dropped" % (rs.ObjectName(o) or str(o)[:8]))
            old_fix = {}; rs.SetUserText(o, FACE_FIX_TAG, None)
        rs.SetUserText(o, FACE_SIG_TAG, sig)
        for sub, b, top in pieces:
            if b is None: skipped += 1; continue
            for f in b.Faces:
                tone = old_fix.get((sub, f.FaceIndex)) or _classify_face(f, n)
                parts.append("%d:%d=%s" % (sub, f.FaceIndex, tone)); cnt[tone] += 1
                if preview:
                    fb = f.DuplicateFace(False)
                    fb.Transform(top)
                    att = rdo.ObjectAttributes(); att.LayerIndex = pli
                    att.ColorSource = rdo.ObjectColorSource.ColorFromObject; att.ObjectColor = cols[tone]
                    att.PlotColorSource = rdo.ObjectPlotColorSource.PlotColorFromObject; att.PlotColor = cols[tone]
                    att.SetUserString(PREVIEW_TAG, str(o))
                    att.SetUserString(PREVIEW_FACE_TAG, "%d:%d" % (sub, f.FaceIndex))
                    sc.doc.Objects.AddBrep(fb, att)
        rs.SetUserText(o, FACE_TAG, ";".join(parts))
        if preview:
            rs.SetUserText(o, HIDDEN_TAG, "1"); rs.HideObject(o)
        for t in FACE_TONES: total[t] += cnt[t]
        log("analyze %s pieces=%d faces=%d %s fixes=%d %.1fs" % (rs.ObjectName(o) or str(o)[:8], len(pieces), len(parts),
            dict((t, cnt[t]) for t in FACE_TONES if cnt[t]), len(old_fix), time.time() - t0))
    log("analyze objects=%d total=%s unsupported_pieces=%d preview=%s" % (len(sel), total, skipped, bool(preview)))
    sc.doc.Views.Redraw()

def _make2d(views, job_name, job_gap, gap_frac):
    _ensure_layers()
    _preview_off()
    s = _mm_scale()
    lines_layer = layer_path("lines")
    sel = [o for o in (rs.SelectedObjects() or []) if is_source(o)]
    if not sel:
        sel = [o for o in (rs.AllObjects() or []) if not rs.IsObjectHidden(o) and is_source(o)]
    if not sel: raise Exception("no 3D model selected or visible")
    jobs = {}
    if job_gap is None:
        jobs[job_name] = sel
    else:
        cl = []
        for o in sel:
            b = rs.BoundingBox(o); cl.append([b[0].X, b[0].Y, b[6].X, b[6].Y, [o]])
        cl = _cluster(cl, job_gap)
        cl.sort(key=lambda c: (c[1], c[0]))
        for i, c in enumerate(cl): jobs[str(i + 1)] = c[4]
    log("models=%d jobs=%s views=%s" % (len(sel), sorted(jobs.keys()), views))
    view = sc.doc.Views.ActiveView
    vp = view.ActiveViewport
    # Keep a full copy of the camera: the Make2D command clears the viewport's projection stack, so
    # Push/PopViewProjection alone left the view looking from the last projected direction.
    saved = Rhino.DocObjects.ViewportInfo(vp)
    vp.PushViewProjection()
    made = {}
    try:
        for job in sorted(jobs.keys()):
            objs = jobs[job]
            for o in objs: rs.SetUserText(o, JOB_TAG, job)
            pts = []
            for o in objs:
                b = rs.BoundingBox(o); pts += [b[0], b[6]]
            center = rg.Point3d((min(p.X for p in pts) + max(p.X for p in pts)) / 2.0, (min(p.Y for p in pts) + max(p.Y for p in pts)) / 2.0, (min(p.Z for p in pts) + max(p.Z for p in pts)) / 2.0)
            size = max(max(p.X for p in pts) - min(p.X for p in pts), max(p.Y for p in pts) - min(p.Y for p in pts), max(p.Z for p in pts) - min(p.Z for p in pts))
            for vname in views:
                right, up, zax, d = frame(vname)
                vp.ChangeToParallelProjection(True)
                vp.SetCameraLocation(center - d * (size * 20.0 + 10000.0 * s), False)
                vp.SetCameraDirection(d, False)
                info = Rhino.DocObjects.ViewportInfo(vp)
                info.SetCameraUp(up)
                vp.SetViewProjection(info, False)
                before = set(rs.AllObjects() or [])
                rs.UnselectAllObjects(); rs.SelectObjects(objs)
                t0 = time.time()
                rs.Command("_-Make2D _Enter", False)
                rs.UnselectAllObjects()
                new = [o for o in (rs.AllObjects() or []) if o not in before and rs.IsCurve(o)]
                for o in new:
                    rs.ObjectLayer(o, lines_layer)
                    for k in (JOB_TAG, FACE_TAG, FACE_FIX_TAG, FACE_SIG_TAG, HIDDEN_TAG):   # Make2D copies the source's user text
                        if rs.GetUserText(o, k) is not None: rs.SetUserText(o, k, None)
                    rs.SetUserText(o, TAG, "%s|%s" % (job, vname))
                made[(job, vname)] = new
                log("make2d %s|%s curves=%d %.1fs" % (job, vname, len(new), time.time() - t0))
    finally:
        vp.PopViewProjection()
        vp.SetViewProjection(saved, True)
        view.Redraw()
    allnew = [o for ids in made.values() for o in ids]
    if allnew:
        sizes = {}
        for k, ids in made.items():
            b = bbox(ids)
            if b: sizes[k] = b
        side = max(max(b[2] - b[0], b[3] - b[1]) for b in sizes.values())
        pitch = side * (1 + gap_frac)
        jl = sorted(jobs.keys())
        # Lay the drawings out below the source model (in plan) AND below anything already lying under it in the
        # band of X the new drawings will use (earlier drawings, their print frames, other geometry), so they never
        # land on top of existing objects: row 0 starts one gap below the lowest of them.
        src = bbox(sel)
        X0 = src[0]
        X1 = X0 + len(views) * pitch
        low = src[1]
        newset = set(allnew)
        for ro in sc.doc.Objects:
            if ro.Id in newset or ro.IsHidden: continue
            b = ro.Geometry.GetBoundingBox(True)
            if not b.IsValid: continue
            if b.Max.X < X0 or b.Min.X > X1: continue          # outside the band
            if b.Max.Y > src[3]: continue                      # above the model's bottom-to-top range: not in the way
            low = min(low, b.Min.Y)
        Ytop = low - side * gap_frac * 2.0
        for k, b in sizes.items():
            r = jl.index(k[0]); c = views.index(k[1])
            cx = X0 + c * pitch + side / 2.0
            cy = Ytop - r * pitch - side / 2.0
            rs.MoveObjects(made[k], rg.Vector3d(cx - (b[0] + b[2]) / 2.0, cy - (b[1] + b[3]) / 2.0, 0))
    sc.doc.Views.Redraw()
    return sorted(jobs.keys())

def _view_meshes(job, view, drawing_ids, match_tol):
    """Meshes of the job's 3D sources moved into the drawing's position (view space, z towards the camera).
    Returns [(mesh, bbox)] or None if there are no sources or the drawing doesn't line up with the model."""
    s = _mm_scale()
    srcs = [o for o in (rs.AllObjects() or []) if rs.GetUserText(o, JOB_TAG) == job and is_source(o)]
    if not srcs or view not in VIEWS: return None
    right, up, zax, d = frame(view)
    xfv = rg.Transform.ChangeBasis(rg.Plane.WorldXY, rg.Plane(rg.Point3d.Origin, right, up))
    mp = rg.MeshingParameters.FastRenderMesh
    res = []; ebb = rg.BoundingBox.Empty
    for o in srcs:
        for sub, b, top in _pieces(o):
            if b is None: continue
            bv = b.DuplicateBrep(); bv.Transform(xfv * top); ebb.Union(bv.GetBoundingBox(True))
            m = rg.Mesh()
            for x in (rg.Mesh.CreateFromBrep(bv, mp) or []): m.Append(x)
            if m.Faces.Count: res.append(m)
    if not res: return None
    db = bbox(drawing_ids)
    err = abs((ebb.Max.X - ebb.Min.X) - (db[2] - db[0])) + abs((ebb.Max.Y - ebb.Min.Y) - (db[3] - db[1]))
    if err > (match_tol if match_tol is not None else 2.0 * s): return None
    mv = rg.Transform.Translation(db[0] - ebb.Min.X, db[1] - ebb.Min.Y, 0)
    out = []
    for m in res:
        m.Transform(mv); out.append((m, m.GetBoundingBox(True)))
    return out

def _openings(geos, meshes, tol, amin):
    """Closed areas of the drawing where NO geometry is behind = background seen through an opening (window, ring,
    open tube, slot). Their outer loops are silhouette edges and belong to the thick outline."""
    plane = rg.Plane.WorldXY
    regs = rg.Curve.CreateBooleanRegions(geos, plane, False, tol)
    if regs is None: return []
    big = 1e9
    found = []
    for r in range(regs.RegionCount):
        loops = list(regs.RegionCurves(r))
        if not loops: continue
        areas = []
        for c in loops:
            am = rg.AreaMassProperties.Compute(c)
            areas.append(am.Area if am is not None else 0.0)
        i_out = areas.index(max(areas))
        outer = loops[i_out]; inner = [c for k, c in enumerate(loops) if k != i_out]
        if areas[i_out] < amin: continue
        bb = outer.GetBoundingBox(True)
        pts = []
        for n in (4, 8):
            for i in range(1, n):
                for j in range(1, n):
                    p = rg.Point3d(bb.Min.X + (bb.Max.X - bb.Min.X) * i / float(n), bb.Min.Y + (bb.Max.Y - bb.Min.Y) * j / float(n), 0)
                    if outer.Contains(p, plane, tol) != rg.PointContainment.Inside: continue
                    if any(h.Contains(p, plane, tol) == rg.PointContainment.Inside for h in inner): continue
                    pts.append(p)
            if len(pts) >= 3: break
        if not pts: continue
        hit = False
        for p in pts[:9]:
            for m, mb in meshes:
                if not (mb.Min.X <= p.X <= mb.Max.X and mb.Min.Y <= p.Y <= mb.Max.Y): continue
                if rg.Intersect.Intersection.MeshRay(m, rg.Ray3d(rg.Point3d(p.X, p.Y, big), rg.Vector3d(0, 0, -1))) >= 0:
                    hit = True; break
            if hit: break
        if not hit: found.append(outer)
    return found

def _lines(cluster_tol, only=None, holes=False, jobs=None):
    """Outline: new curves with the joined outer contour (like CurveBoolean) on the outline layer; every original curve stays on the lines layer.
    Openings you can see through (background behind them, checked against the 3D model) are outlined too."""
    _ensure_layers()
    s = _mm_scale()
    tol_bool = 0.05 * s
    lines_layer = layer_path("lines")
    drs = tagged()
    groups = {}
    for k, ids in drs.items():
        cur = [o for o in ids if kind_of(o) == "curve"]
        if cur: groups[k] = cur
    if not groups:
        cur = [o for o in (rs.AllObjects() or []) if rs.IsCurve(o) and not rs.IsObjectHidden(o)]
        boxes = []
        for o in cur:
            b = rs.BoundingBox(o); boxes.append([b[0].X, b[0].Y, b[6].X, b[6].Y, [o]])
        ext = max([max(b[2] - b[0], b[3] - b[1]) for b in boxes] or [1.0])
        tol = cluster_tol if cluster_tol is not None else ext * 0.02
        boxes = _cluster(boxes, tol)
        for i, c in enumerate(sorted(boxes, key=lambda c: (-c[1], c[0]))): groups[("?", str(i))] = c[4]
        log("untagged: %d drawings grouped by proximity (tol=%.2f)" % (len(groups), tol))
    gi = _layer_index("outline")
    for k in sorted([k for k in groups.keys() if (only is None or k[1] in only) and (jobs is None or k[0] in jobs)]):
        t0 = time.time()
        ids = []
        for o in groups[k]:                      # outlines from a previous run are rebuilt
            if rs.GetUserText(o, PERIM_TAG): rs.DeleteObject(o)
            else: ids.append(o)
        if not ids: continue
        geos = [sc.doc.Objects.FindId(o).Geometry.DuplicateCurve() for o in ids]
        regs = rg.Curve.CreateBooleanRegions(geos, rg.Plane.WorldXY, True, tol_bool)
        outers = []; hole_loops = []
        n = regs.RegionCount if regs else 0
        for r in range(n):                      # every separate island is its own region
            loops = list(regs.RegionCurves(r))
            big = None; barea = 0
            for oc in loops:
                ar = rg.AreaMassProperties.Compute(oc)
                if ar is not None and ar.Area > barea: barea, big = ar.Area, oc
            if big is None: continue
            ori = big.ClosedCurveOrientation(rg.Vector3d.ZAxis)
            for oc in loops:
                if oc.ClosedCurveOrientation(rg.Vector3d.ZAxis) == ori: outers.append(oc)
                else: hole_loops.append(oc)
        for o in ids: rs.ObjectLayer(o, lines_layer)
        opening_loops = []; op_note = "n/a"
        if k[0] != "?":
            meshes = _view_meshes(k[0], k[1], ids, None)
            if meshes:
                db = bbox(ids)
                amin = max(4.0 * s * s, (db[2] - db[0]) * (db[3] - db[1]) * 1e-5)
                opening_loops = _openings([sc.doc.Objects.FindId(o).Geometry.DuplicateCurve() for o in ids], meshes, tol_bool, amin)
                op_note = str(len(opening_loops))
            else:
                op_note = "no model match"
        made = 0
        for oc in outers + opening_loops + (hole_loops if holes else []):
            # Merge collinear / co-circular pieces: a thick outline split into segments (e.g. where holes touch the
            # edge) shows tiny white notches at the joints, because Rhino draws each segment with butt ends.
            try:
                simp = oc.Simplify(rg.CurveSimplifyOptions.All, tol_bool, math.radians(0.5))
                if simp is not None: oc = simp
            except Exception:
                pass
            att = rdo.ObjectAttributes(); att.LayerIndex = gi
            if k[0] != "?": att.SetUserString(TAG, "%s|%s" % k)
            att.SetUserString(PERIM_TAG, "1")
            sc.doc.Objects.AddCurve(oc.DuplicateCurve(), att); made += 1
        log("lines %s|%s curves=%d outlines=%d (length %.1f) see_through_openings=%s holes=%d islands=%d %.1fs" % (k[0], k[1], len(ids), made, sum(c.GetLength() for c in outers), op_note, len(hole_loops), n, time.time() - t0))
    sc.doc.Views.Redraw()

def _mix_rgb(n, rgb):
    """Gray for a normal in PIECE axes: blend of side / front / top colors weighted by the squared components."""
    wx, wy, wz = n.X * n.X, n.Y * n.Y, n.Z * n.Z
    t = (wx + wy + wz) or 1.0
    return tuple((wx * rgb["side"][i] + wy * rgb["front"][i] + wz * rgb["top"][i]) / t for i in range(3))

def _gradient(m, mv, vis, rgb, ox, oy, bins=12, out_bins=6):
    """Linear gradient for a curved face in this view: pick the 2D direction along which its gray changes most
    (tested every 5 degrees, `bins` bands) and use the mean gray of `out_bins` bands as color stops (handles
    symmetric cases such as a cylinder seen from the front: dark - medium - dark).
    Rhino 8 only DISPLAYS gradients correctly with at most 8 stops and with stops exactly at 0 and 1 (otherwise the
    end of the gradient shows a wrong flat color), so the result is out_bins (6) bands + the two end stops."""
    if m.Normals.Count != m.Vertices.Count: m.Normals.ComputeNormals()
    vids = set()
    for fi in vis:
        f = mv.Faces[fi]
        vids.update([f.A, f.B, f.C, f.D])
    pts = []
    for vi in vids:
        p = mv.Vertices[vi]
        pts.append((p.X, p.Y, _mix_rgb(m.Normals[vi], rgb)))
    if len(pts) < 3: return None
    lum = lambda c: 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]
    best = None
    for a in range(0, 180, 5):
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        ts = [x * ca + y * sa for x, y, c in pts]
        t0, t1 = min(ts), max(ts)
        if t1 - t0 <= 1e-9: continue
        acc = [[0, 0.0, [0.0, 0.0, 0.0]] for _ in range(bins)]
        for t, (x, y, c) in zip(ts, pts):
            b = min(bins - 1, int((t - t0) / (t1 - t0) * bins))
            acc[b][0] += 1; acc[b][1] += lum(c)
            for i in range(3): acc[b][2][i] += c[i]
        mean = sum(lum(c) for x, y, c in pts) / len(pts)
        score = sum(k * (sl / k - mean) ** 2 for k, sl, sc_ in acc if k)
        if best is None or score > best[0]: best = (score, ca, sa, t0, t1, acc)
    if best is None: return None
    score, ca, sa, t0, t1, acc = best
    acc = [[0, [0.0, 0.0, 0.0]] for _ in range(out_bins)]
    for x, y, c in pts:
        b = min(out_bins - 1, int(((x * ca + y * sa) - t0) / (t1 - t0) * out_bins))
        acc[b][0] += 1
        for i in range(3): acc[b][1][i] += c[i]
    stops = []
    for b, (k, sc_) in enumerate(acc):
        if k: stops.append(((b + 0.5) / out_bins, tuple(int(round(v / k)) for v in sc_)))
    if not stops: return None
    stops = [(0.0, stops[0][1])] + stops + [(1.0, stops[-1][1])]   # <= 8 stops, ends at 0 and 1
    # gradient line through the face center, from t0 to t1 along the chosen direction
    cx = sum(x for x, y, c in pts) / len(pts); cy = sum(y for x, y, c in pts) / len(pts)
    tc = cx * ca + cy * sa
    p0 = rg.Point3d(cx + (t0 - tc) * ca + ox, cy + (t0 - tc) * sa + oy, 0)
    p1 = rg.Point3d(cx + (t1 - tc) * ca + ox, cy + (t1 - tc) * sa + oy, 0)
    return p0, p1, stops

def _fills(redo, match_tol, only=None, jobs=None):
    """Fills with ONE fixed tone per face (from analyze(); analyzed on the fly when missing), the same in every view.
    Planar faces: exact projected edges. Curved faces: outline of their front-facing mesh triangles.
    Overlaps are ordered by measuring the real depth of both faces at a point of the overlap; hatches are drawn
    back to front and always behind the lines."""
    _ensure_layers()
    _preview_off()
    s = _mm_scale()
    TOL = 0.05 * s
    if match_tol is None:
        match_tol = 2.0 * s
    plane = rg.Plane.WorldXY
    flat = rg.Transform.PlanarProjection(plane)
    big = 1e7 * s
    nsamp = int(STYLE["face_samples"])
    pat = sc.doc.HatchPatterns.FindName(STYLE["hatch_pattern"]); pidx = pat.Index if pat is not None else 0
    Lidx = dict((t, _layer_index(FACE_TONE_KEYS[t])) for t in FACE_TONES)
    rgb = {}
    for t in ("top", "front", "side"):
        c = sc.doc.Layers[Lidx[t]].Color; rgb[t] = (c.R, c.G, c.B)
    mp = rg.MeshingParameters.QualityRenderMesh
    drs = tagged()
    todo = sorted([k for k in drs.keys() if any(kind_of(o) == "curve" for o in drs[k]) and (only is None or k[1] in only)
                   and (jobs is None or k[0] in jobs)])
    if not todo: raise Exception("no tagged drawings (run make2d or label first)")
    meshes_cache = {}

    def face_meshes(b):
        ms = rg.Mesh.CreateFromBrep(b, mp)
        if ms is not None and len(ms) == b.Faces.Count: return list(ms)
        res = []
        for f in b.Faces:
            mm = rg.Mesh.CreateFromBrep(f.DuplicateFace(False), mp)
            m1 = rg.Mesh()
            for x in (mm or []): m1.Append(x)
            res.append(m1)
        return res

    def zhit(mesh, x, y):
        t = rg.Intersect.Intersection.MeshRay(mesh, rg.Ray3d(rg.Point3d(x, y, big), rg.Vector3d(0, 0, -1)))
        return None if t < 0 else big - t

    def inner_points(rc, holes=(), k=7, limit=24):
        """Points inside rc and outside every hole loop (holes of either face: a face with an opening must not be
        sampled where its opening is, or the depth test can't decide and the fallback order may be wrong)."""
        def ok(p):
            if rc.Contains(p, plane, TOL) != rg.PointContainment.Inside: return False
            return not any(h.Contains(p, plane, TOL) == rg.PointContainment.Inside for h in holes)
        pts = []
        am = rg.AreaMassProperties.Compute(rc)
        if am is not None:
            c = am.Centroid; c.Z = 0
            if ok(c): pts.append(c)
        bb = rc.GetBoundingBox(True)
        for i in range(1, k):
            for j in range(1, k):
                p = rg.Point3d(bb.Min.X + (bb.Max.X - bb.Min.X) * i / float(k), bb.Min.Y + (bb.Max.Y - bb.Min.Y) * j / float(k), 0)
                if ok(p): pts.append(p)
        return pts[:limit]

    for key in todo:
        job, view = key
        t0 = time.time()
        if view not in VIEWS:
            log("%s|%s: unknown view" % key); continue
        right, up, zax, d = frame(view)
        xfv = rg.Transform.ChangeBasis(rg.Plane.WorldXY, rg.Plane(rg.Point3d.Origin, right, up))
        curves_ids = [o for o in drs[key] if kind_of(o) == "curve" and not rs.GetUserText(o, PERIM_TAG)]
        if redo:
            for o in [o for o in drs[key] if kind_of(o) == "hatch"]: rs.DeleteObject(o)
        elif any(kind_of(o) == "hatch" for o in drs[key]):
            log("fills %s|%s already exist (redo=True to rebuild)" % key); continue
        srcs = [o for o in (rs.AllObjects() or []) if rs.GetUserText(o, JOB_TAG) == job and is_source(o)]
        if not srcs: log("fills %s|%s: no 3D source geometry" % key); continue
        items = []; ebb = rg.BoundingBox.Empty
        st = {"unsupported": 0, "auto_analyzed": 0, "edge_on": 0, "hidden": 0}
        for o in srcs:
            tones = face_tones(o)
            pieces = _pieces(o)
            sig = _faces_sig(pieces)
            if tones and rs.GetUserText(o, FACE_SIG_TAG) != sig:
                if rs.GetUserText(o, FACE_FIX_TAG):
                    log("WARNING %s: geometry changed since the manual face fixes were made; fixes dropped" % (rs.ObjectName(o) or str(o)[:8]))
                    rs.SetUserText(o, FACE_FIX_TAG, None)
                tones = {}
            if not tones:
                rs.SetUserText(o, FACE_SIG_TAG, sig)
                parts = []
                for sub, b, top in pieces:
                    if b is None: continue
                    for f in b.Faces:
                        t = _classify_face(f, nsamp); tones[(sub, f.FaceIndex)] = t; parts.append("%d:%d=%s" % (sub, f.FaceIndex, t))
                rs.SetUserText(o, FACE_TAG, ";".join(parts)); st["auto_analyzed"] += 1
            for sub, b, top in pieces:
                if b is None: st["unsupported"] += 1; continue
                solid = b.IsSolid
                if solid and b.SolidOrientation == rg.BrepSolidOrientation.Inward: b.Flip()
                xf = xfv * top
                bv = b.DuplicateBrep(); bv.Transform(xf); ebb.Union(bv.GetBoundingBox(True))
                ck = (str(o), sub)
                if ck not in meshes_cache: meshes_cache[ck] = face_meshes(b)
                fms = meshes_cache[ck]
                for f in b.Faces:
                    m = fms[f.FaceIndex]
                    if m is None or m.Faces.Count == 0: st["unsupported"] += 1; continue
                    tone = tones.get((sub, f.FaceIndex)) or _classify_face(f, nsamp)
                    mv = m.DuplicateMesh(); mv.Transform(xf); mv.FaceNormals.ComputeFaceNormals()
                    vis = [i for i in range(mv.Faces.Count) if (not solid) or mv.FaceNormals[i].Z > 1e-3]
                    if not vis: st["hidden"] += 1; continue
                    if tone != "grad" and f.IsPlanar(TOL):
                        loops = []
                        for lp in f.Loops:
                            c = lp.To3dCurve()
                            if c is None: continue
                            c = c.ToNurbsCurve()      # an ArcCurve cannot become an ellipse: projecting it keeps a circle
                            c.Transform(xf); c.Transform(flat); loops.append(c)
                    else:
                        mvis = mv.DuplicateMesh()
                        visset = set(vis)
                        back = [i for i in range(mvis.Faces.Count) if i not in visset]
                        if back: mvis.Faces.DeleteFaces(back); mvis.Compact()
                        loops = [rg.PolylineCurve(pl) for pl in (mvis.GetOutlines(plane) or []) if pl.Count > 3]
                        for c in loops: c.Transform(flat)
                    loops = [c for c in loops if c.IsClosed]
                    if not loops: st["edge_on"] += 1; continue
                    outers = []
                    for c in loops:
                        pt = c.PointAtStart
                        if not any(c2 is not c and c2.Contains(pt, plane, TOL) == rg.PointContainment.Inside for c2 in loops): outers.append(c)
                    area = 0.0
                    for c in outers:
                        am = rg.AreaMassProperties.Compute(c)
                        if am is not None: area += am.Area
                    bb = rg.BoundingBox.Empty
                    for c in outers: bb.Union(c.GetBoundingBox(True))
                    zs = [mv.Vertices[mv.Faces[i].A].Z for i in vis]
                    holes_l = [c for c in loops if not any(c is c2 for c2 in outers)]
                    items.append({"tone": tone, "loops": loops, "outers": outers, "holes": holes_l, "area": area, "bb": bb, "m": m, "mv": mv,
                                  "vis": vis, "z": sum(zs) / len(zs), "name": "%s/%d/%d" % (rs.ObjectName(o) or str(o)[:8], sub, f.FaceIndex)})
        if not items: log("fills %s|%s: nothing visible" % key); continue
        db = bbox(curves_ids)
        err = abs((ebb.Max.X - ebb.Min.X) - (db[2] - db[0])) + abs((ebb.Max.Y - ebb.Min.Y) - (db[3] - db[1]))
        if err > match_tol:
            log("fills %s|%s DRAWING DOES NOT MATCH MODEL (difference %.2f): stop and ask the user" % (job, view, err)); continue
        ox, oy = db[0] - ebb.Min.X, db[1] - ebb.Min.Y
        amin = max(4.0 * s * s, (db[2] - db[0]) * (db[3] - db[1]) * 1e-5)
        items = [it for it in items if it["area"] >= amin]
        N = len(items)
        # depth order: for every pair whose projections overlap, measure which face is really in front
        succ = [set() for _ in range(N)]; indeg = [0] * N; pairs = 0; edges = 0
        for i in range(N):
            A = items[i]
            for j in range(i + 1, N):
                B = items[j]
                if (A["bb"].Max.X <= B["bb"].Min.X + TOL or B["bb"].Max.X <= A["bb"].Min.X + TOL or
                        A["bb"].Max.Y <= B["bb"].Min.Y + TOL or B["bb"].Max.Y <= A["bb"].Min.Y + TOL): continue
                pairs += 1
                decided = False
                # fast path: sample points of one face that fall inside the other (outside both faces' holes)
                for P_, Q_, pi, qi in ((A, B, i, j), (B, A, j, i)):
                    if decided: break
                    if "pts" not in P_:
                        P_["pts"] = []
                        for oc_ in P_["outers"]: P_["pts"] += inner_points(oc_, P_["holes"], 6, 25)
                    for p in P_["pts"]:
                        qb = Q_["bb"]
                        if not (qb.Min.X < p.X < qb.Max.X and qb.Min.Y < p.Y < qb.Max.Y): continue
                        if not any(oc_.Contains(p, plane, TOL) == rg.PointContainment.Inside for oc_ in Q_["outers"]): continue
                        if any(h.Contains(p, plane, TOL) == rg.PointContainment.Inside for h in Q_["holes"]): continue
                        zp = zhit(P_["mv"], p.X, p.Y); zq = zhit(Q_["mv"], p.X, p.Y)
                        if zp is None or zq is None or abs(zp - zq) <= TOL: continue
                        back_i, front_i = (pi, qi) if zp < zq else (qi, pi)
                        if front_i not in succ[back_i]:
                            succ[back_i].add(front_i); indeg[front_i] += 1; edges += 1
                        decided = True; break
                for ca in A["outers"]:          # exact fallback: a point inside the true overlap region
                    for cb in B["outers"]:
                        if decided: break
                        for rc in (rg.Curve.CreateBooleanIntersection(ca, cb, TOL) or []):
                            if decided: break
                            if not rc.IsClosed: continue
                            am = rg.AreaMassProperties.Compute(rc)
                            if am is None or am.Area < amin: continue
                            for p in inner_points(rc, A["holes"] + B["holes"]):
                                za = zhit(A["mv"], p.X, p.Y); zb = zhit(B["mv"], p.X, p.Y)
                                if za is None or zb is None or abs(za - zb) <= TOL: continue
                                back_i, front_i = (i, j) if za < zb else (j, i)
                                if front_i not in succ[back_i]:
                                    succ[back_i].add(front_i); indeg[front_i] += 1; edges += 1
                                decided = True; break
        import heapq
        heap = [(items[i]["z"], i) for i in range(N) if indeg[i] == 0]; heapq.heapify(heap)
        done = [False] * N; order = []; cycles = 0
        while len(order) < N:
            if not heap:
                i = min((items[k]["z"], k) for k in range(N) if not done[k])[1]
                heap.append((items[i]["z"], i)); cycles += 1
            z, i = heapq.heappop(heap)
            if done[i]: continue
            done[i] = True; order.append(i)
            for j in succ[i]:
                indeg[j] -= 1
                if indeg[j] == 0 and not done[j]: heapq.heappush(heap, (items[j]["z"], j))
        cnt = dict((t, 0) for t in FACE_TONES); grad_fail = 0
        mv_xf = rg.Transform.Translation(ox, oy, 0)
        for rank, i in enumerate(order):
            it = items[i]
            crvs = []
            for c in it["loops"]:
                c2 = c.DuplicateCurve(); c2.Transform(mv_xf); crvs.append(c2)
            hs = rg.Hatch.Create(crvs, pidx, 0.0, 1.0, TOL)
            if not hs: continue
            tone = it["tone"]
            if tone == "grad":
                g = None
                try:
                    g = _gradient(it["m"], it["mv"], it["vis"], rgb, ox, oy)
                    if g:
                        cg = Rhino.Display.ColorGradient()
                        cg.GradientType = Rhino.Display.GradientType.Linear
                        cg.StartPoint = g[0]; cg.EndPoint = g[1]
                        cg.SetColorStops([Rhino.Display.ColorStop(sd.Color.FromArgb(*c), t) for t, c in g[2]])
                        for h in hs: h.SetGradientFill(cg)
                except Exception as ex:
                    g = None; log("gradient %s: %s" % (it["name"], ex))
                if not g:
                    grad_fail += 1
                    nn = it["m"].Normals
                    if nn.Count == 0: it["m"].Normals.ComputeNormals(); nn = it["m"].Normals
                    avg = rg.Vector3d(0, 0, 0)
                    for k in range(nn.Count): avg += rg.Vector3d(abs(nn[k].X), abs(nn[k].Y), abs(nn[k].Z))
                    ax = [avg.X, avg.Y, avg.Z]; tone = ("side", "front", "top")[ax.index(max(ax))]
            att = rdo.ObjectAttributes(); att.LayerIndex = Lidx[tone]; att.SetUserString(TAG, "%s|%s" % key)
            att.DisplayOrder = rank - N - 1          # negative: always below the lines (order 0), back to front
            for h in hs: sc.doc.Objects.AddHatch(h, att)
            cnt[tone] += 1
        log("fills %s|%s faces=%d %s pairs=%d depth_edges=%d cycles=%d gradient_fallback=%d skipped=%s %.1fs" % (
            job, view, N, dict((t, cnt[t]) for t in FACE_TONES if cnt[t]), pairs, edges, cycles, grad_fail, st, time.time() - t0))
    sc.doc.Views.Redraw()

def _dimensions(text_frac, off_mult, redo, override, chain=False, diam=None):
    """Thin gray dimensions, text inside the dimension line, optional chained partials and the overall size.
    Width below, height on the left. Isometric views are never dimensioned."""
    _ensure_layers()
    override = override or {}
    diam = diam or {}
    dims_layer = layer_path("dims")
    drs = tagged()
    keys = sorted([k for k in drs.keys() if not k[1].startswith("iso") and any(kind_of(o) == "curve" for o in drs[k])])
    if not keys:
        log("dimensions: no non-isometric views"); return
    boxes = {}
    for k in keys: boxes[k] = bbox([o for o in drs[k] if kind_of(o) == "curve"])
    # Text size PER JOB: every view of one model shares a size (2 % of that job's largest drawing), but a small model
    # never inherits the huge text of a big model elsewhere in the same file.
    params = {}
    for job in sorted(set(k[0] for k in keys)):
        side_j = max(max(b[2] - b[0], b[3] - b[1]) for k, b in boxes.items() if k[0] == job)
        th = side_j * text_frac
        params[job] = {"side": side_j, "text_h": th, "off1": th * off_mult, "off2": th * off_mult + th * 2.6,
                       "style": _dim_style(th)}
    _dimensions_draw(keys, drs, boxes, params, redo, override, diam, chain, dims_layer)

def _dim_style(text_h):
    """Create or update the dimension style 'TD Dims <text height>' and return its name."""
    ds = sc.doc.DimStyles
    prefix = STYLE["dim_style_prefix"]
    sname = ("%s %d" % (prefix, int(round(text_h)))) if text_h >= 1.0 else ("%s %.3f" % (prefix, text_h))
    existing = ds.FindName(sname)
    base = existing or ds.FindName(STYLE["dim_base_style"]) or ds.Current
    ns = base.Duplicate()
    ns.Name = sname
    ns.DimensionScale = text_h / base.TextHeight if base.TextHeight else 1.0
    def setp(nm, val):
        try: setattr(ns, nm, val)
        except Exception as e: log("dim style: could not set %s (%s)" % (nm, e))
    sc_ = ns.DimensionScale if ns.DimensionScale else 1.0
    setp("TextHorizontalAlignment", rdo.TextHorizontalAlignment.Center)
    setp("TextVerticalAlignment", rdo.TextVerticalAlignment.Middle)
    setp("DimTextLocation", rdo.DimensionStyle.TextLocation.InDimLine)
    setp("TextGap", 0.25 * text_h / sc_)
    setp("ExtensionLineOffset", 0.4 * text_h / sc_)
    setp("ExtensionLineExtension", 0.2 * text_h / sc_)
    setp("DecimalSeparator", STYLE["dim_decimal_separator"])
    setp("LengthResolution", STYLE["dim_decimals"])
    setp("ZeroSuppress", rdo.DimensionStyle.ZeroSuppression.SuppressTrailing)
    ends = STYLE.get("dim_ends", "bars")
    arrow = "None" if ends == "bars" else STYLE["dim_arrow"]
    try:
        at = getattr(rdo.DimensionStyle.ArrowType, arrow)
        setp("ArrowType1", at); setp("ArrowType2", at)
    except Exception as e:
        log("dim style: unknown arrow %s (%s)" % (arrow, e))
    setp("ArrowLength", STYLE["dim_arrow_frac"] * text_h / sc_)
    ext = ends in ("bars", "classic")
    setp("SuppressExtension1", not ext); setp("SuppressExtension2", not ext)
    if ends == "bars":
        # Fixed-length extension lines are measured from the dimension line: same length on both sides = a bar
        # centered on each end, whatever the distance to the object.
        bar = STYLE["dim_bar_frac"] * text_h / sc_
        setp("FixedExtensionLength", bar)
        setp("FixedExtensionOn", True)
        setp("ExtensionLineExtension", bar)
    else:
        setp("FixedExtensionOn", False)
    setp("DimensionLineExtension", 0.0)
    try: setp("FitArrow", rdo.DimensionStyle.ArrowFit.ArrowsInside)
    except Exception as e: log("dim style: FitArrow (%s)" % e)
    if existing is None: ds.Add(ns, False)
    else: ds.Modify(ns, existing.Id, False)
    log("dim style %s: %s (text %.3g)" % ("created" if existing is None else "updated", sname, text_h))
    return sname

def _dimensions_draw(keys, drs, boxes, params, redo, override, diam, chain, dims_layer):
    def levels(curves, lo, hi, axis, span, tol, side, text_h):
        vals = []
        for c in curves:
            cv = rs.coercecurve(c)
            if cv is None or not cv.IsLinear(tol): continue
            a, b = cv.PointAtStart, cv.PointAtEnd
            dx, dy = abs(b.X - a.X), abs(b.Y - a.Y)
            if axis == "y" and dy < tol and dx >= 0.2 * span: vals.append((a.Y + b.Y) / 2.0)
            if axis == "x" and dx < tol and dy >= 0.2 * span: vals.append((a.X + b.X) / 2.0)
        vals = sorted(v for v in vals if lo + tol < v < hi - tol)
        # a partial shorter than ~3 text heights can't hold its text: merge it into the next one
        min_seg = max(side * 0.008, text_h * 3.0)
        out = [lo]
        for v in vals:
            if v - out[-1] >= min_seg: out.append(v)
        if hi - out[-1] < min_seg and len(out) > 1: out.pop()
        out.append(hi)
        return out

    made = 0
    for k in keys:
        crv = [o for o in drs[k] if kind_of(o) == "curve"]
        if any(kind_of(o) == "dim" for o in drs[k]):
            if redo:
                for o in [o for o in drs[k] if kind_of(o) == "dim"]: rs.DeleteObject(o)
            else:
                log("dimensions %s|%s already exist (redo=True to rebuild)" % k); continue
        x0, y0, x1, y1 = boxes[k]
        P = params[k[0]]
        side, text_h, off1, off2, sname = P["side"], P["text_h"], P["off1"], P["off2"], P["style"]
        tol = side * 0.003
        xs = levels(crv, x0, x1, "x", y1 - y0, tol, side, text_h) if chain else [x0, x1]
        ys = levels(crv, y0, y1, "y", x1 - x0, tol, side, text_h) if chain else [y0, y1]
        if len(xs) - 2 > 10: xs = [x0, x1]; log("%s|%s: too many width partials, overall only" % k)
        if len(ys) - 2 > 10: ys = [y0, y1]; log("%s|%s: too many height partials, overall only" % k)
        specs = []
        for i in range(len(xs) - 1):
            if len(xs) > 2:
                specs.append((rg.Point3d(xs[i], y0, 0), rg.Point3d(xs[i + 1], y0, 0), rg.Point3d((xs[i] + xs[i + 1]) / 2.0, y0 - off1, 0), "w", False))
        specs.append((rg.Point3d(x0, y0, 0), rg.Point3d(x1, y0, 0), rg.Point3d((x0 + x1) / 2.0, y0 - (off2 if len(xs) > 2 else off1), 0), "w", True))
        for i in range(len(ys) - 1):
            if len(ys) > 2:
                specs.append((rg.Point3d(x0, ys[i], 0), rg.Point3d(x0, ys[i + 1], 0), rg.Point3d(x0 - off1, (ys[i] + ys[i + 1]) / 2.0, 0), "h", False))
        specs.append((rg.Point3d(x0, y0, 0), rg.Point3d(x0, y1, 0), rg.Point3d(x0 - (off2 if len(ys) > 2 else off1), (y0 + y1) / 2.0, 0), "h", True))
        for p1, p2, pd, kk, total in specs:
            dm = rs.AddAlignedDimension(p1, p2, pd, sname)
            rs.ObjectLayer(dm, dims_layer)
            rs.SetUserText(dm, TAG, "%s|%s" % k)
            t = override.get((k[0], k[1], kk)) if total else None
            if t: rs.DimensionUserText(dm, t)
            elif total and diam.get((k[0], k[1], kk)): rs.DimensionUserText(dm, DIAMETER_SIGN + "<>")
            made += 1
    sc.doc.Views.Redraw()
    log("dimensions=%d (chain=%s; values measured from the drawing unless override/diam)" % (made, chain))

def _print_frames(margin_frac, gap_frac, round_to, redo):
    _ensure_layers()
    s = _mm_scale()
    frames_layer = layer_path("frames")
    if round_to is None:
        round_to = STYLE["frame_round_mm"] * s
    old = [o for o in (rs.ObjectsByLayer(frames_layer) or []) if (rs.ObjectName(o) or "").startswith(FRAME_PREFIX)]
    drs = tagged()
    keys = list(drs.keys())
    if not keys: raise Exception("no tagged drawings")
    framed = set(rs.ObjectName(o)[len(FRAME_PREFIX):] for o in old)
    S_old = None
    if old and not redo:
        # Only add the missing frames, same size as the existing ones (same export scale), in free space below.
        keys = [k for k in keys if "%s_%s" % k not in framed]
        if not keys:
            log("print frames already exist for every drawing (redo=True rebuilds them all and re-lays the drawings out)"); return
        b0 = bbox([old[0]]); S_old = b0[2] - b0[0]
    else:
        for o in old: rs.DeleteObject(o)
    boxes = dict((k, bbox(drs[k])) for k in keys)
    side = max(max(b[2] - b[0], b[3] - b[1]) for b in boxes.values())
    S = math.ceil((side * (1 + 2 * margin_frac)) / round_to) * round_to
    if S_old is not None:
        if S > S_old + 1e-6:
            log("WARNING new drawings need %.0f frames but the existing ones are %.0f: the new frames are %.0f, so the "
                "two sets would export at different scales; run print_frames(redo=True) to make every frame the same "
                "size again (ask the user first: it re-lays out every drawing)" % (S, S_old, S))
        S = S_old if S <= S_old + 1e-6 else S
    pitch = S * (1 + gap_frac)
    jobs = sorted(set(k[0] for k in keys))
    views = sorted(set(k[1] for k in keys), key=lambda v: VIEW_ORDER.index(v) if v in VIEW_ORDER else 99)
    allb = bbox([o for k in keys for o in drs[k]])
    X0, Y1 = allb[0], allb[3]        # grid grows right and down from the drawings' top-left corner...
    srcs = [o for o in (rs.AllObjects() or []) if rs.GetUserText(o, JOB_TAG) in jobs and is_source(o)]
    sb = bbox(srcs) if srcs else None
    if sb:                           # ...but always starts below every source model, so it never covers them
        X0, Y1 = sb[0], sb[1] - S * gap_frac
    if S_old is not None:            # adding frames: also below every existing object in that band (older frames)
        movers = set(o for k in keys for o in drs[k])
        X1 = X0 + len(views) * pitch
        top_lim = sb[3] if sb else allb[3]
        for ro in sc.doc.Objects:
            if ro.Id in movers or ro.IsHidden: continue
            b = ro.Geometry.GetBoundingBox(True)
            if not b.IsValid or b.Max.X < X0 or b.Min.X > X1 or b.Max.Y > top_lim: continue
            Y1 = min(Y1, b.Min.Y - S * gap_frac)
    log("print frames: largest drawing=%.2f -> frame %.2f x %.2f, %d jobs x %d views%s" % (
        side, S, S, len(jobs), len(views), " (added to existing frames)" if S_old is not None else ""))
    for k in sorted(keys, key=lambda k: (jobs.index(k[0]), views.index(k[1]))):
        r, c = jobs.index(k[0]), views.index(k[1])
        cx = X0 + c * pitch + S / 2.0
        cy = Y1 - r * pitch - S / 2.0
        b = boxes[k]
        rs.MoveObjects(drs[k], rg.Vector3d(cx - (b[0] + b[2]) / 2.0, cy - (b[1] + b[3]) / 2.0, 0))
        h = S / 2.0
        sq = rs.AddPolyline([rg.Point3d(cx - h, cy - h, 0), rg.Point3d(cx + h, cy - h, 0), rg.Point3d(cx + h, cy + h, 0), rg.Point3d(cx - h, cy + h, 0), rg.Point3d(cx - h, cy - h, 0)])
        rs.ObjectLayer(sq, frames_layer); rs.ObjectName(sq, "%s%s_%s" % (FRAME_PREFIX, k[0], k[1]))
    sc.doc.Views.Redraw()
    bad = 0
    drs2 = tagged()
    tol_chk = 0.01 * s
    for k in keys:
        sq = [o for o in (rs.ObjectsByLayer(frames_layer) or []) if rs.ObjectName(o) == "%s%s_%s" % (FRAME_PREFIX, k[0], k[1])]
        if not sq: bad += 1; continue
        sb = bbox(sq); cb = bbox(drs2[k])
        if abs((sb[2] - sb[0]) - S) > tol_chk or abs((sb[0] + sb[2]) / 2 - (cb[0] + cb[2]) / 2) > s or abs((sb[1] + sb[3]) / 2 - (cb[1] + cb[3]) / 2) > s: bad += 1
    log("print_frames=%d failed_checks=%d" % (len(keys), bad))

def _label(mapping, cluster_tol, source_job):
    src_sel = [o for o in (rs.SelectedObjects() or []) if is_source(o)] if source_job else []
    cur = [o for o in (rs.AllObjects() or []) if rs.IsCurve(o) and not rs.IsObjectHidden(o) and rs.GetUserText(o, TAG) is None]
    boxes = []
    for o in cur:
        b = rs.BoundingBox(o); boxes.append([b[0].X, b[0].Y, b[6].X, b[6].Y, [o]])
    ext = max([max(b[2] - b[0], b[3] - b[1]) for b in boxes] or [1.0])
    tol = cluster_tol if cluster_tol is not None else ext * 0.02
    boxes = _cluster(boxes, tol)
    boxes = sorted(boxes, key=lambda c: (-round(c[1] / (ext * 0.5)), c[0]))
    for i, c in enumerate(boxes):
        log("drawing %d: %.1f x %.1f curves=%d x=%.1f..%.1f y=%.1f..%.1f" % (i, c[2] - c[0], c[3] - c[1], len(c[4]), c[0], c[2], c[1], c[3]))
    others = [o for o in (rs.AllObjects() or []) if not rs.IsObjectHidden(o) and kind_of(o) in ("hatch", "dim") and rs.GetUserText(o, TAG) is None]
    for idx, job, view in mapping:
        c = boxes[idx]
        for o in c[4]: rs.SetUserText(o, TAG, "%s|%s" % (job, view))
        for o in others:
            b = rs.BoundingBox(o)
            cx, cy = (b[0].X + b[6].X) / 2.0, (b[0].Y + b[6].Y) / 2.0
            if c[0] - ext * 0.1 <= cx <= c[2] + ext * 0.1 and c[1] - ext * 0.1 <= cy <= c[3] + ext * 0.1:
                rs.SetUserText(o, TAG, "%s|%s" % (job, view))
        log("labeled drawing %d as %s|%s" % (idx, job, view))
    if source_job:
        for o in src_sel: rs.SetUserText(o, JOB_TAG, source_job)
        log("sources marked=%d as job %s" % (len(src_sel), source_job))

def _clean(job, what, frames, unmark):
    n = {"curve": 0, "hatch": 0, "dim": 0, "frame": 0}
    for o in (rs.AllObjects() or []):
        t = rs.GetUserText(o, TAG)
        if not t: continue
        if job is not None and t.split("|")[0] != job: continue
        k = kind_of(o)
        if k in what:
            rs.DeleteObject(o); n[k] += 1
    if frames:
        for o in (rs.ObjectsByLayer(layer_path("frames")) or []):
            nm = rs.ObjectName(o) or ""
            if nm.startswith(FRAME_PREFIX) and (job is None or nm.startswith("%s%s_" % (FRAME_PREFIX, job))):
                rs.DeleteObject(o); n["frame"] += 1
    if unmark:
        for o in (rs.AllObjects() or []):
            j = rs.GetUserText(o, JOB_TAG)
            if j and (job is None or j == job): rs.SetUserText(o, JOB_TAG, None)
    log("deleted=%s" % n)
    sc.doc.Views.Redraw()

# ============================ public API ============================

def _run(fn, *args):
    _start()
    try:
        fn(*args)
    except Exception as ex:
        import traceback
        log("ERR " + str(ex) + " " + traceback.format_exc().replace("\n", "/")[:400])
    _finish()

def ensure_layers():
    """Create the skill layers if missing (every step does this automatically)."""
    _run(_ensure_layers)

def analyze(preview=True):
    """Classify every face of the selected (or all visible) 3D objects ONCE, with a fixed tone used in every view:
    top (+-Z) light, front (+-Y, seen in the Front view) medium, side (+-X) dark, 'grad' for curved faces that
    turn from one orientation into another. Stored as user text td_faces; td_faces_fix overrides it by hand.
    preview=True hides the sources and shows colored face copies (STYLE preview_rgb: top blue, front green,
    side purple, gradient orange);
    preview=False only removes the preview and shows the sources again (after re-analyzing)."""
    _run(_analyze, preview)

def set_face_tone(tone):
    """Force the tone ('top', 'front', 'side', 'grad'; None = back to automatic) of the faces selected in the
    analysis preview. Stored as td_faces_fix on the source object; run fills(redo=True) afterwards."""
    _run(_set_face_tone, tone)

def set_fill_color(base=None, lightness=None):
    """Recolor the fill layers from ONE base color (None = grays), e.g. (200, 60, 60) red, (60, 110, 200) blue.
    lightness: optional (light, medium, dark) CIELAB L* levels, default STYLE fill_lightness (91, 79, 67).
    Solid fills follow at once (they are by layer); run fills(redo=True) afterwards to rebuild the gradients."""
    _run(_set_fill_color, base, lightness)

def preview_off():
    """Remove the analysis preview and show the hidden sources again."""
    _run(_preview_off)

def make2d(views, job_name="A", job_gap=None, gap_frac=0.25):
    """Make2D of the selection (or everything visible) in the given views. job_gap: split into jobs by gaps."""
    _run(_make2d, list(views), job_name, job_gap, gap_frac)

def lines(cluster_tol=None, only=None, holes=False):
    """Joined outer outline on the outline layer. only: list of views; holes=True also thickens holes."""
    _run(_lines, cluster_tol, only, holes)

def fills(redo=False, match_tol=None, only=None):
    """Gray fills with one fixed tone per 3D face (see analyze), gradients on curved faces that change orientation.
    only: list of views (e.g. ['top']); None = all."""
    _run(_fills, redo, match_tol, only)

def dimensions(text_frac=None, off_mult=None, redo=False, override=None, chain=False, diam=None):
    """override: {(job, view, 'w' or 'h'): 'text'} replaces the overall dimension text.
    chain=True: add chained partial dimensions.
    diam: {(job, view, 'w' or 'h'): True} prefixes the overall dimension with a diameter sign."""
    _run(_dimensions, text_frac or STYLE["dim_text_frac"], off_mult or STYLE["dim_offset_mult"], redo, override, chain, diam)

def print_frames(margin_frac=None, gap_frac=None, round_to=None, redo=False):
    """Equal-size white frames centered on every drawing, laid out as a grid (rows = jobs, columns = views)."""
    _run(_print_frames, margin_frac or STYLE["frame_margin_frac"], gap_frac or STYLE["frame_gap_frac"], round_to, redo)

def run_all(views, job_name="A", job_gap=None, with_fills=True, with_dimensions=True, with_frames=True,
            override=None, chain=False, diam=None):
    """Full pipeline: layers, make2d, lines, fills, dimensions (non-isometric only) and print frames.
    Fills use the face tones stored by analyze(); faces never analyzed are classified on the fly."""
    _start()
    new_jobs = {}                      # lines/fills only touch the jobs made by THIS run, not every drawing in the file
    steps = [("make2d", lambda: new_jobs.update(j=_make2d(list(views), job_name, job_gap, 0.25))),
             ("lines", lambda: _lines(None, jobs=new_jobs.get("j")))]
    if with_fills: steps.append(("fills", lambda: _fills(False, None, jobs=new_jobs.get("j"))))
    if with_dimensions: steps.append(("dimensions", lambda: _dimensions(STYLE["dim_text_frac"], STYLE["dim_offset_mult"], False, override, chain, diam)))
    if with_frames: steps.append(("print_frames", lambda: _print_frames(STYLE["frame_margin_frac"], STYLE["frame_gap_frac"], None, False)))
    for name, fn in steps:
        try:
            fn()
        except Exception as ex:
            import traceback
            log("ERR in %s: %s %s" % (name, ex, traceback.format_exc().replace("\n", "/")[:300]))
            break
    _finish()

def label(mapping=None, cluster_tol=None, source_job=None):
    """Register drawings made by hand. Without mapping: only lists them. mapping: [(index, job, view), ...]"""
    _run(_label, mapping or [], cluster_tol, source_job)

def clean(job=None, what=("curve", "hatch", "dim"), frames=False, unmark=True):
    """Delete ONLY what the skill created (tagged objects). Ask the user before calling it."""
    _run(_clean, job, what, frames, unmark)
