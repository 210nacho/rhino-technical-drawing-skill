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

VERSION = "2.0"   # public v2: dimensions read from the 3D model, sheets, centre and hidden lines (v1 = overall dimensions only)

# ============================ STYLE (edit this block to change the look) ============================
# All layers live under one parent layer so they never mix with the user's own layers.
# Colors are RGB, plot weights in mm. Distances in mm are scaled to the document units automatically.
STYLE = {
    "root_layer": "Technical Drawing",
    "layers": {
        # key:        (sub-layer name,  RGB,             plot weight)
        "outline":    ("Outline",       (0, 0, 0),       0.40),   # joined outer silhouette (thick)
        "lines":      ("Lines",         (0, 0, 0),       0.13),   # every Make2D curve (thin)
        "edges":      ("Visible Edges", (0, 0, 0),       0.40),   # technical mode: real visible edges, thick (ISO 128)
        "dims":       ("Dimensions",    (120, 120, 120), 0.13),   # dimensions (thin, gray)
        "frames":     ("Print Frames",  (255, 255, 255), 0.13),   # equal-size white frames for export
        "center":     ("Center Lines",  (0, 0, 0),       0.18),   # axes of holes and shafts (long dash, dot)
        "hidden":     ("Hidden Lines",  (0, 0, 0),       0.18),   # hidden edges, on request (dashed)
        "sheet":      ("Sheet::Lines",  (0, 0, 0),       0.25),   # sheet(): title block lines, texts, view titles
        "sheet_frame": ("Sheet::Frame", (0, 0, 0),       0.70),   # sheet(): drawing border (ISO 5457)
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
    "dim_decimals": "auto",          # "auto": whole mm for big objects (furniture), 1 decimal for small parts; or 0/1/2
    "dim_integer_from": 300.0,       # "auto": a job whose largest drawing is at least this many mm gets whole numbers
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
    # Dimension mode: "presentation" = the look above (thin gray, bars); "technical" = the values in
    # STYLE_TECHNICAL below win (black, filled arrows, full extension lines, comma decimals, ISO 129-1 style).
    "dim_mode": "presentation",
    # Feature dimensions (read from the 3D model, not from the 2D lines):
    "dim_features": True,            # diameters (n x D), radii (n x R) and hole positions
    "dim_positions": "baseline",     # hole positions: "baseline" (all from one reference edge) or "chain"
    "dim_ordinate_after": 4,         # more hole positions than this on one axis -> ordinate dimensions (one row)
    "dim_once": True,               # each overall size only once, in the first view that shows it
    "dim_view_pref": ["front", "top", "right", "left", "back"],  # where a feature gets dimensioned first
    # Centre lines (ISO 128-2 type 04.1): a cross on every whole circle seen face-on, an axis along shafts and pins.
    # "technical" = only with technical dimensions, True = always, False = never.
    "center_lines": "technical",
    "center_overshoot_mm": 3.0,      # how far centre lines run past the circle / the part, on paper
    # Line patterns on paper (mm); scaled per object so they print at this size at the drawing's scale
    "center_pattern": (8.0, 1.5, 1.0, 1.5),   # long dash, gap, short dash, gap
    "hidden_pattern": (3.0, 1.5),             # dash, gap
    # Sheet (sheet()): ISO paper in model space at a standard scale, first-angle layout, title block, view titles
    "sheet_size": "A3",
    "sheet_text_mm": 3.5,            # dimension text height on paper; dimensions are redone when far from it
    "sheet_tolerance": "ISO 2768-m", # general tolerance printed in the title block (the user can change it)
    "sheet_labels": {
        "en": {"front": "FRONT VIEW", "top": "TOP VIEW", "right": "RIGHT SIDE VIEW", "left": "LEFT SIDE VIEW",
               "back": "REAR VIEW", "iso": "ISOMETRIC VIEW", "ref": "REFERENCE", "title": "TITLE",
               "number": "DRAWING No.", "author": "DRAWN BY", "date": "DATE", "scale": "SCALE", "units": "UNITS",
               "material": "MATERIAL", "tolerance": "GENERAL TOLERANCE", "sheet": "SHEET", "owner": "OWNER",
               "projection": "FIRST ANGLE"},
        "es": {"front": "VISTA FRONTAL", "top": "VISTA SUPERIOR", "right": "VISTA LATERAL DERECHA",
               "left": "VISTA LATERAL IZQUIERDA", "back": "VISTA POSTERIOR", "iso": "VISTA ISOMETRICA",
               "ref": "REFERENCIA", "title": "TITULO", "number": "PLANO N.", "author": "DIBUJO", "date": "FECHA",
               "scale": "ESCALA", "units": "UNIDADES", "material": "MATERIAL", "tolerance": "TOLERANCIA GENERAL",
               "sheet": "HOJA", "owner": "PROPIETARIO", "projection": "PRIMER DIEDRO"},
    },
    # Print frames
    "frame_margin_frac": 0.07,       # margin around the largest drawing
    "frame_gap_frac": 0.20,          # gap between frames
    "frame_round_mm": 50.0,          # frame side rounded up to multiples of this
    # Display
    "print_display": True,           # turn on Rhino's Print Display after every step (shows real line weights)
}
# Overrides used when STYLE["dim_mode"] == "technical" (manufacturing drawing look).
STYLE_TECHNICAL = {
    "dim_rgb": (0, 0, 0),            # black dimensions (gray reads as decoration and vanishes in copies)
    "dim_ends": "classic",           # extension lines down to the object
    "dim_arrow": "SolidTriangle",    # filled arrows, the universal mechanical terminator
    "dim_arrow_frac": 0.8,
    "dim_decimal_separator": ",",    # ISO uses a decimal comma
    "dim_text_frac": 0.025,
}
# =====================================================================================================

def _ds(key):
    """Dimension setting for the current mode."""
    if STYLE.get("dim_mode") == "technical" and key in STYLE_TECHNICAL:
        return STYLE_TECHNICAL[key]
    return STYLE[key]

TAG = "td_drawing"          # user text on everything the skill creates: "<job>|<view>"
JOB_TAG = "td_job"          # user text on the 3D source objects: "<job>"
PERIM_TAG = "td_perim"      # user text on the outline curves created by lines()
FRAME_PREFIX = "TD_Print_"  # object name of print frames: TD_Print_<job>_<view>
SHEET_TAG = "td_sheet"      # user text on everything sheet() draws (frame, title block, view titles): "<job>"
AUX_TAG = "td_aux"          # user text on centre lines ("center") and hidden lines ("hidden"); they also carry TAG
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
    TIMES_SIGN = unichr(215)
except NameError:
    DIAMETER_SIGN = chr(216)      # Python 3
    TIMES_SIGN = chr(215)

LOG = []
def log(m): LOG.append(str(m))

def layer_path(key):
    return STYLE["root_layer"] + "::" + STYLE["layers"][key][0]

def set_dim_mode(mode):
    """'presentation' or 'technical'; remembered in the document so later calls keep the same look."""
    if mode not in ("presentation", "technical"): raise Exception("dim mode must be 'presentation' or 'technical'")
    STYLE["dim_mode"] = mode
    sc.doc.Strings.SetString("td_dim_mode", mode)

def _start():
    del LOG[:]
    try:
        m = sc.doc.Strings.GetValue("td_dim_mode")
        if m in ("presentation", "technical"): STYLE["dim_mode"] = m
    except Exception:
        pass
    for o in [o for o in (rs.AllObjects() or []) if rs.ObjectName(o) == LOG_POINT]:
        rs.DeleteObject(o)

def _by_layer(ids=None):
    """Force color, plot color, plot weight and linetype of skill objects to come from their layer
    (Make2D and hatch creation can leave object-level overrides). ids=None -> every tagged object."""
    if ids is None:
        ids = [o for o in (rs.AllObjects() or []) if rs.GetUserText(o, TAG)]
        ids += [o for o in (rs.ObjectsByLayer(layer_path("frames")) or []) if (rs.ObjectName(o) or "").startswith(FRAME_PREFIX)]
        ids += [o for o in (rs.AllObjects() or []) if rs.GetUserText(o, SHEET_TAG)]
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
    if rs.GetUserText(o, AUX_TAG): return "aux"     # centre lines, hidden lines: never part of the drawing outline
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

def _dimensions(text_frac, off_mult, redo, override, chain=False, diam=None, features=None, positions=None, once=None,
                only_jobs=None):
    """Dimensions of every non-isometric view. Width below, height on the left. Isometric views are never dimensioned.
    features=True (default STYLE dim_features): read the 3D model and add diameters, radii and hole positions,
    each overall size only once (once=True). features=False: the old overall (+ chain) dimensions per view."""
    if text_frac is None: text_frac = _ds("dim_text_frac")   # after _start() has read the document's mode
    if features is None: features = STYLE.get("dim_features", True)
    if positions is None: positions = STYLE.get("dim_positions", "baseline")
    if once is None: once = STYLE.get("dim_once", True)
    _ensure_layers()
    override = override or {}
    diam = diam or {}
    dims_layer = layer_path("dims")
    drs = tagged()
    keys = sorted([k for k in drs.keys() if not k[1].startswith("iso") and any(kind_of(o) == "curve" for o in drs[k])
                   and (only_jobs is None or k[0] in only_jobs)])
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
        dec = _job_decimals(side_j)
        params[job] = {"side": side_j, "text_h": th, "off1": th * off_mult, "off2": th * off_mult + th * 2.6,
                       "style": _dim_style(th, dec), "dec": dec}
    if features:
        _dimensions_features(keys, drs, boxes, params, redo, override, diam, positions, once, dims_layer)
        # line weights: technical drawings show every visible edge thick (ISO 128), presentation keeps outline + thin
        _edge_weights(keys, STYLE.get("dim_mode") == "technical")
        # centre lines interrupted where any dimension text of the view sits on them (all passes done)
        now = tagged()
        for k in keys:
            ids_ = now.get(k) or []
            ctr = [o for o in ids_ if rs.GetUserText(o, AUX_TAG) == "center"]
            dms = [o for o in ids_ if kind_of(o) == "dim"]
            if ctr and dms: _break_at_texts(ctr, dms, 0.3 * params[k[0]]["text_h"])
    else:
        _dimensions_draw(keys, drs, boxes, params, redo, override, diam, chain, dims_layer)

def _job_decimals(side):
    """Decimals of one job's dimensions: STYLE dim_decimals, or with "auto" whole mm for objects whose largest
    drawing is at least dim_integer_from mm (furniture: 18 + 764 + 18, not 18,0 + 763,9 + 18,1) and 1 decimal below."""
    d = STYLE.get("dim_decimals", "auto")
    if d == "auto":
        return 0 if side >= STYLE.get("dim_integer_from", 300.0) * _mm_scale() else 1
    return int(d)

def _fmt(v, dec):
    """A value as the dimension shows it (rounded, trailing zeros removed, STYLE decimal separator)."""
    s = ("%." + str(dec) + "f") % round(v, dec)
    if "." in s: s = s.rstrip("0").rstrip(".")
    return s.replace(".", _ds("dim_decimal_separator"))

def _dim_style(text_h, dec=1):
    """Create or update the dimension style 'TD Dims <text height>' and return its name."""
    ds = sc.doc.DimStyles
    prefix = STYLE["dim_style_prefix"] + (" T" if STYLE.get("dim_mode") == "technical" else "")
    # the dimension layer color follows the mode (gray for presentation, black for technical)
    li = sc.doc.Layers.FindByFullPath(layer_path("dims"), -1)
    if li >= 0:
        rgb = _ds("dim_rgb") if STYLE.get("dim_mode") == "technical" else STYLE["layers"]["dims"][1]
        lay = sc.doc.Layers[li]
        col = sd.Color.FromArgb(rgb[0], rgb[1], rgb[2])
        if lay.Color.ToArgb() != col.ToArgb():
            lay.Color = col; lay.PlotColor = col; lay.CommitChanges()
    # the name carries the exact text height (2 decimals): two sizes never share (and overwrite) one style
    sname = "%s %s%s" % (prefix, ("%.2f" % text_h).rstrip("0").rstrip("."), "" if dec == 1 else " d%d" % dec)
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
    setp("DecimalSeparator", _ds("dim_decimal_separator"))
    setp("LengthResolution", dec)
    setp("ZeroSuppress", rdo.DimensionStyle.ZeroSuppression.SuppressTrailing)
    ends = _ds("dim_ends")
    arrow = "None" if ends == "bars" else _ds("dim_arrow")
    try:
        at = getattr(rdo.DimensionStyle.ArrowType, arrow)
        setp("ArrowType1", at); setp("ArrowType2", at)
    except Exception as e:
        log("dim style: unknown arrow %s (%s)" % (arrow, e))
    setp("ArrowLength", _ds("dim_arrow_frac") * text_h / sc_)
    # leaders of diameter/radius dimensions use the same terminator
    try:
        setp("LeaderArrowType", getattr(rdo.DimensionStyle.ArrowType, "SolidTriangle" if arrow == "None" else arrow))
        setp("LeaderArrowLength", _ds("dim_arrow_frac") * text_h / sc_ if arrow != "None" else 0.8 * text_h / sc_)
    except Exception as e:
        log("dim style: leader arrow (%s)" % e)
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
    # no loose center cross from radius/diameter dimensions (centre lines are a drawing element of their own)
    try: setp("CenterMarkType", getattr(rdo.DimensionStyle.CenterMarkStyle, "None"))
    except Exception as e: log("dim style: center mark (%s)" % e)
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

# ---- feature dimensions: diameters, radii and hole positions read from the 3D model ----

def _view_xform(job, view, curve_ids, match_tol=None):
    """(world -> drawing transform of one view, job breps in world axes), or None when the drawing
    doesn't line up with its 3D model (moved, scaled or edited by hand)."""
    s = _mm_scale()
    srcs = [o for o in (rs.AllObjects() or []) if rs.GetUserText(o, JOB_TAG) == job and is_source(o)]
    if not srcs or view not in VIEWS or not curve_ids: return None
    right, up, zax, d = frame(view)
    xfv = rg.Transform.ChangeBasis(rg.Plane.WorldXY, rg.Plane(rg.Point3d.Origin, right, up))
    breps = []; ebb = rg.BoundingBox.Empty
    for o in srcs:
        for sub, b, top in _pieces(o):
            if b is None: continue
            bw = b.DuplicateBrep(); bw.Transform(top); breps.append(bw)
            bv = bw.DuplicateBrep(); bv.Transform(xfv); ebb.Union(bv.GetBoundingBox(True))
    if not breps or not ebb.IsValid: return None
    db = bbox(curve_ids)
    err = abs((ebb.Max.X - ebb.Min.X) - (db[2] - db[0])) + abs((ebb.Max.Y - ebb.Min.Y) - (db[3] - db[1]))
    if err > (match_tol if match_tol is not None else 2.0 * s): return None
    return rg.Transform.Translation(db[0] - ebb.Min.X, db[1] - ebb.Min.Y, 0) * xfv, breps

def _canon_axis(v):
    """Unit axis pointing to the positive hemisphere, so both directions of one axis compare equal."""
    v = rg.Vector3d(v); v.Unitize()
    for c in (v.X, v.Y, v.Z):
        if abs(c) > 1e-9:
            if c < 0: v.Reverse()
            break
    return v

def _round_features(breps, tol):
    """Cylindrical faces grouped by axis line + radius: [{c, ax, r, full}]. full = a whole circle (hole, pin,
    shaft: gets a diameter); otherwise an arc (fillet, rounded end: gets a radius). c = mid point of the axis."""
    raw = []
    for b in breps:
        for f in b.Faces:
            try:
                ok, cyl = f.TryGetCylinder(tol * 10)
            except Exception:
                ok = False
            if not ok or cyl.Radius <= tol: continue
            ax = _canon_axis(cyl.Axis)
            c0 = cyl.Center
            pl = rg.Plane(rg.Point3d.Origin, ax)
            bins = set(); hs = []; vote = 0
            du, dv = f.Domain(0), f.Domain(1)
            for i in range(17):
                for j in range(17):
                    u = du.ParameterAt(i / 16.0); v = dv.ParameterAt(j / 16.0)
                    if f.IsPointOnFace(u, v) == rg.PointFaceRelation.Exterior: continue
                    w = f.PointAt(u, v) - c0
                    h = w * ax
                    w = w - ax * h
                    a = math.degrees(math.atan2(w * pl.YAxis, w * pl.XAxis)) % 360.0
                    bins.add(int(a // 30.0) % 12); hs.append(h)
                    vote += 1 if f.NormalAt(u, v) * w > 0 else -1   # BrepFace normals already follow the orientation
            if hs: raw.append((c0, ax, cyl.Radius, bins, min(hs), max(hs), vote))
    groups = []
    gt = tol * 10
    for c0, ax, r, bins, h0, h1, vote in raw:
        for g in groups:
            if abs(g["r"] - r) > gt or abs(g["ax"] * ax) < 1.0 - 1e-6: continue
            w = c0 - g["c0"]; off = w * g["ax"]; w = w - g["ax"] * off
            if w.Length > gt: continue
            g["bins"] |= bins; g["h0"] = min(g["h0"], h0 + off); g["h1"] = max(g["h1"], h1 + off); g["vote"] += vote
            break
        else:
            groups.append({"c0": c0, "ax": ax, "r": r, "bins": set(bins), "h0": h0, "h1": h1, "vote": vote})
    out = []
    for g in groups:
        out.append({"c": g["c0"] + g["ax"] * ((g["h0"] + g["h1"]) / 2.0), "ax": g["ax"], "r": g["r"],
                    "full": len(g["bins"]) >= 12,      # whole circle: hole, pin, shaft
                    "half": len(g["bins"]) >= 6,       # at least a half circle: slot end, rounded end (has a centre to locate)
                    "convex": g["vote"] > 0,           # shaft/pin/rounded end (True) or hole/inner fillet (False)
                    "length": g["h1"] - g["h0"]})
    return out

def _is_aligned(breps, tol):
    """True when most planar area faces the world axes (the views then show true sizes and steps).
    A part rotated in plan (e.g. 30 degrees) is not aligned: its positions/steps are skipped."""
    tot = ok_a = 0.0
    for b in breps:
        for f in b.Faces:
            try:
                ok, pl = f.TryGetPlane(tol)
            except Exception:
                ok = False
            if not ok: continue
            am = rg.AreaMassProperties.Compute(f.DuplicateFace(False))
            a = am.Area if am is not None else 0.0
            tot += a
            n = pl.Normal
            if max(abs(n.X), abs(n.Y), abs(n.Z)) > 0.999: ok_a += a
    return tot == 0 or ok_a / tot >= 0.6

def _match_circle(geos, c2, r, tol):
    """Drawing curves that are circles/arcs centred on c2 with radius r: [(curve, Arc)] (visible edges only,
    hidden lines are not in the drawing)."""
    hits = []
    for cv in geos:
        if cv is None: continue
        ok, arc = cv.TryGetArc(tol)
        if not ok:
            okc, circ = cv.TryGetCircle(tol)
            if not okc: continue
            arc = rg.Arc(circ, 2.0 * math.pi)
        if abs(arc.Radius - r) > tol: continue
        if math.hypot(arc.Center.X - c2.X, arc.Center.Y - c2.Y) > tol: continue
        hits.append((cv, arc))
    return hits

def _exit_point(c, dirv, box, margin):
    """Point along dirv from c just outside the drawing box (text of small diameters/radii goes outside)."""
    x0, y0, x1, y1 = box
    ts = []
    if dirv.X > 1e-9: ts.append((x1 + margin - c.X) / dirv.X)
    if dirv.X < -1e-9: ts.append((x0 - margin - c.X) / dirv.X)
    if dirv.Y > 1e-9: ts.append((y1 + margin - c.Y) / dirv.Y)
    if dirv.Y < -1e-9: ts.append((y0 - margin - c.Y) / dirv.Y)
    t = min(ts) if ts else margin
    return c + dirv * max(t, margin)

def _world_axis(v):
    a = [abs(v.X), abs(v.Y), abs(v.Z)]
    return "xyz"[a.index(max(a))]

def _dim_attr(layer_index, tag):
    a = rdo.ObjectAttributes()
    a.LayerIndex = layer_index
    a.SetUserString(TAG, tag)
    return a

def _tight_style(sname):
    """Variant of a dimension style for segments too short for arrows + text: dots instead of arrows
    (ISO 129-1 allows dots or oblique strokes where space is limited)."""
    ds = sc.doc.DimStyles
    tname = sname + " tight"
    base = ds.FindName(sname)
    existing = ds.FindName(tname)
    ns = base.Duplicate(); ns.Name = tname
    try:
        at = getattr(rdo.DimensionStyle.ArrowType, "Dot")
        ns.ArrowType1 = at; ns.ArrowType2 = at
        ns.ArrowLength = base.ArrowLength * 0.45
    except Exception as e:
        log("tight style: %s" % e)
    if existing is None: ds.Add(ns, False)
    else: ds.Modify(ns, existing.Id, False)
    return ds.FindName(tname)

def _text_len(n_chars, th):
    """Room a dimension needs along its line: text + a gap + two terminators, in drawing units."""
    return (n_chars * 0.75 + 2.5) * th

def _lin_dim(p1, p2, horizontal, offset, dst, attr, text=None, text_at=None):
    """Horizontal (measures X) or vertical (measures Y) dimension whose line sits at y=offset / x=offset.
    Vertical text reads from the right (ISO 129-1). text_at: world point for the text (short segments)."""
    if horizontal:
        pl = rg.Plane.WorldXY
        lp = rg.Point3d((p1.X + p2.X) / 2.0, offset, 0)
        want = abs(p2.X - p1.X)
    else:
        pl = rg.Plane(rg.Point3d.Origin, rg.Vector3d.YAxis, -rg.Vector3d.XAxis)
        lp = rg.Point3d(offset, (p1.Y + p2.Y) / 2.0, 0)
        want = abs(p2.Y - p1.Y)
    dim = rg.LinearDimension.Create(rg.AnnotationType.Rotated, dst, pl, pl.XAxis, p1, p2, lp, 0.0)
    if dim is None:
        log("dimension: could not create %.2f" % want); return None
    if abs(dim.NumericValue - want) > max(want * 1e-4, 1e-6):
        log("dimension: measured %.3f instead of %.3f" % (dim.NumericValue, want))
    if text_at is not None:
        try:
            ok, u, v = dim.Plane.ClosestParameter(text_at)   # the dimension's own plane (origin moves)
            dim.UseDefaultTextPoint = False
            dim.TextPosition = rg.Point2d(u, v)
        except Exception as e:
            log("dimension: text position (%s)" % e)
    oid = sc.doc.Objects.AddLinearDimension(dim, attr)
    if text: rs.DimensionUserText(oid, text)
    _NEW_DIMS.append(oid)
    return oid

# ---- clash removal: dimension texts must not be crossed by other lines or touch other texts ----
_NEW_DIMS = []   # ids of the dimensions created by the current run, in creation order

def _segments(c, n=24):
    if c is None: return []
    if c.IsLinear(1e-6): return [(c.PointAtStart, c.PointAtEnd)]
    ts = c.DivideByCount(n, True)
    if not ts: return [(c.PointAtStart, c.PointAtEnd)]
    ps = [c.PointAt(t) for t in ts]
    if c.IsClosed: ps.append(ps[0])
    return list(zip(ps[:-1], ps[1:]))

def _seg_hits_rect(a, b, r):
    """2D segment a-b against rectangle r=(x0, y0, x1, y1) (Liang-Barsky clipping)."""
    x0, y0, x1, y1 = r
    dx, dy = b.X - a.X, b.Y - a.Y
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, a.X - x0), (dx, x1 - a.X), (-dy, a.Y - y0), (dy, y1 - a.Y)):
        if abs(p) < 1e-12:
            if q < 0: return False
        else:
            t = q / p
            if p < 0:
                if t > t1: return False
                if t > t0: t0 = t
            else:
                if t < t0: return False
                if t < t1: t1 = t
    return True

def _segs_cross(a, b, c, d):
    """2D segments a-b and c-d intersect (proper crossing or touching)."""
    def orient(p, q, r_):
        v = (q.X - p.X) * (r_.Y - p.Y) - (q.Y - p.Y) * (r_.X - p.X)
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    return o1 != o2 and o3 != o4

def _rects_overlap(r, q):
    return not (r[2] < q[0] or q[2] < r[0] or r[3] < q[1] or q[3] < r[1])

def _text_rect(oid, g):
    """Text rectangle of a dimension in drawing coordinates. Built from the text centre (TextPosition, in the
    dimension's plane) and the real text height (style height x dimension scale): the TextEntity that Explode()
    returns is NOT scaled by the dimension scale, so its box is far too small to detect clashes."""
    try:
        ds = sc.doc.DimStyles.FindId(g.DimensionStyleId)
        h = ds.TextHeight * (ds.DimensionScale if ds.DimensionScale else 1.0)
        txt = rs.DimensionText(oid) or ""
        w = max(1, len(txt)) * 0.7 * h + 0.3 * h
        if isinstance(g, rg.OrdinateDimension):
            # ordinate: the text sits at the end of the leader, along it (vertical leaders -> vertical text)
            lp = g.Plane.PointAt(g.LeaderPoint.X, g.LeaderPoint.Y)
            dp = g.Plane.PointAt(g.DefPoint.X, g.DefPoint.Y)
            d_ = lp - dp; d_.Z = 0
            if d_.Length < 1e-9: return None
            d_.Unitize()
            c = lp + d_ * (w / 2.0 + 0.3 * h)
            if abs(d_.X) > abs(d_.Y):
                return (c.X - w / 2.0, c.Y - h / 2.0, c.X + w / 2.0, c.Y + h / 2.0)
            return (c.X - h / 2.0, c.Y - w / 2.0, c.X + h / 2.0, c.Y + w / 2.0)
        c = g.Plane.PointAt(g.TextPosition.X, g.TextPosition.Y)
        if isinstance(g, rg.RadialDimension):
            # radial dimensions: TextPosition is the end of the leader; the text starts one text height (the
            # landing) beyond it, on the side away from the circle
            try:
                cen = g.Plane.PointAt(g.CenterPoint.X, g.CenterPoint.Y)
                right = c.X >= cen.X
            except Exception:
                right = True
            x0 = c.X + h if right else c.X - h - w
            return (x0, c.Y - h / 2.0, x0 + w, c.Y + h / 2.0)
        along_x = True
        if isinstance(g, rg.LinearDimension):
            along_x = abs(g.Plane.XAxis.X) > 0.5     # vertical dimensions have vertical text
        hw, hh = (w / 2.0, h / 2.0) if along_x else (h / 2.0, w / 2.0)
        return (c.X - hw, c.Y - hh, c.X + hw, c.Y + hh)
    except Exception:
        return None

def _dim_parts(oid):
    """(line segments, text rectangles) of a dimension: its exploded lines and its real text rectangle."""
    ro = sc.doc.Objects.FindId(oid)
    if ro is None: return [], []
    segs, rects = [], []
    try:
        parts = ro.Geometry.Explode() or []
    except Exception:
        parts = []
    for p in parts:
        if isinstance(p, rg.Curve):
            segs += _segments(p, 12)
    r = _text_rect(oid, ro.Geometry)
    if r is not None: rects.append(r)
    return segs, rects

def _replace_dim(oid, geo):
    ro = sc.doc.Objects.FindId(oid)
    nid = sc.doc.Objects.AddLinearDimension(geo, ro.Attributes.Duplicate())
    sc.doc.Objects.Delete(oid, True)
    return nid

def _declutter(ids, curve_ids, th, fixed=()):
    """Move linear dimension texts that are crossed by a line (extension lines of other dimensions, the drawing)
    or touch another text: slide along their own dimension line first, then beside it. fixed: dimensions that
    count as obstacles but are never moved. Returns ids (some replaced)."""
    m = 0.12 * th
    draw = []
    for o in curve_ids: draw += _segments(rs.coercecurve(o))
    ids = list(ids)
    info = dict((o, _dim_parts(o)) for o in list(ids) + list(fixed))
    moved = stuck = 0
    for idx in range(len(ids)):
        oid = ids[idx]
        g = sc.doc.Objects.FindId(oid).Geometry
        if not isinstance(g, rg.LinearDimension) or not info[oid][1]: continue
        def clash(rects, me):
            osegs = [s for k, v in info.items() if k != me for s in v[0]] + draw
            orects = [r for k, v in info.items() if k != me for r in v[1]]
            g2 = 0.35 * th   # two texts need a clear gap, or "100" next to "3" reads as "100,3"
            for r in rects:
                rr = (r[0] - m, r[1] - m, r[2] + m, r[3] + m)
                if any(_seg_hits_rect(a, b, rr) for a, b in osegs): return True
                rt = (r[0] - g2, r[1] - g2, r[2] + g2, r[3] + g2)
                if any(_rects_overlap(rt, q) for q in orects): return True
            return False
        if not clash(info[oid][1], oid): continue
        a1, a2 = g.Arrowhead1End, g.Arrowhead2End
        lo, hi, v = min(a1.X, a2.X), max(a1.X, a2.X), a1.Y
        r0 = info[oid][1][0]
        horiz = abs(g.Plane.XAxis.X) > 0.5
        w = (r0[2] - r0[0]) if horiz else (r0[3] - r0[1])
        cands = []
        cur = g.TextPosition
        flo, fhi = lo + w / 2.0 + 0.8 * th, hi - w / 2.0 - 0.8 * th
        if abs(cur.Y - v) > 0.5 * th:
            # the text was put beside its line on purpose (short segment): keep that distance, try the other side,
            # then a bit further out; never back onto the line, where it collides with its neighbours
            off_ = cur.Y - v
            for vv in (cur.Y, v - off_, v + 2.0 * off_, v - 2.0 * off_):
                for du in (0.0, -0.6 * w, 0.6 * w):
                    cands.append((cur.X + du, vv))
        else:
            if fhi >= flo:
                for f in (0.5, 0.3, 0.7, 0.2, 0.8, 0.4, 0.6, 0.1, 0.9):
                    cands.append((min(max(lo + f * (hi - lo), flo), fhi), v))
            for s in (-1.0, 1.0):
                cands.append(((lo + hi) / 2.0 if fhi >= flo else cur.X, v + s * 1.1 * th))
        orig = g.Duplicate()
        done = False
        for u, vv in cands:
            d2 = orig.Duplicate()
            d2.UseDefaultTextPoint = False
            d2.TextPosition = rg.Point2d(u, vv)
            nid = _replace_dim(oid, d2)
            info.pop(oid, None); info[nid] = _dim_parts(nid)
            ids[idx] = nid; oid = nid
            if not clash(info[nid][1], nid):
                done = True; break
        if done: moved += 1
        else:
            nid = _replace_dim(oid, orig); info.pop(oid, None); info[nid] = _dim_parts(nid); ids[idx] = nid
            stuck += 1
    if moved or stuck: log("declutter: moved %d texts, %d still crowded" % (moved, stuck))
    return ids

def _extremes(geos, box, tol):
    """Real points of the drawing on each side of its box, so extension lines start on the object and not on
    the empty corner of the box (rounded corners, arcs): {'L','R','B','T'}. L/R = lowest point on the left/right
    side (widths are dimensioned below), B/T = leftmost point on the bottom/top side (heights on the left)."""
    x0, y0, x1, y1 = box
    pts = []
    for cv in geos:
        if cv is None: continue
        ps = cv.DivideByCount(64, True)
        if ps: pts += [cv.PointAt(t) for t in ps]
        pts += [cv.PointAtStart, cv.PointAtEnd]
    def pick(cond, key, snap):
        # the measured coordinate is snapped to the exact box side, the other one comes from the real point
        c = [p for p in pts if cond(p)]
        q = min(c, key=key) if c else None
        return snap(q)
    return {"L": pick(lambda p: abs(p.X - x0) <= tol, lambda p: p.Y, lambda q: rg.Point3d(x0, q.Y if q else y0, 0)),
            "R": pick(lambda p: abs(p.X - x1) <= tol, lambda p: p.Y, lambda q: rg.Point3d(x1, q.Y if q else y0, 0)),
            "B": pick(lambda p: abs(p.Y - y0) <= tol, lambda p: p.X, lambda q: rg.Point3d(q.X if q else x0, y0, 0)),
            "T": pick(lambda p: abs(p.Y - y1) <= tol, lambda p: p.X, lambda q: rg.Point3d(q.X if q else x0, y1, 0)),
            # the same for a chain placed above (highest points) or on the right (rightmost points)
            "LT": pick(lambda p: abs(p.X - x0) <= tol, lambda p: -p.Y, lambda q: rg.Point3d(x0, q.Y if q else y1, 0)),
            "RT": pick(lambda p: abs(p.X - x1) <= tol, lambda p: -p.Y, lambda q: rg.Point3d(x1, q.Y if q else y1, 0)),
            "BR": pick(lambda p: abs(p.Y - y0) <= tol, lambda p: -p.X, lambda q: rg.Point3d(q.X if q else x1, y0, 0)),
            "TR": pick(lambda p: abs(p.Y - y1) <= tol, lambda p: -p.X, lambda q: rg.Point3d(q.X if q else x1, y1, 0))}

def _planar_levels(breps, tol):
    """World coordinates of the planar faces facing each world axis: {'x': [...], 'y': [...], 'z': [...]}.
    Between two consecutive levels there is a thickness, a step or a shoulder."""
    lv = {"x": [], "y": [], "z": []}
    for b in breps:
        for f in b.Faces:
            try:
                ok, pl = f.TryGetPlane(tol)
            except Exception:
                ok = False
            if not ok: continue
            n = pl.Normal
            for key, c, val in (("x", n.X, pl.Origin.X), ("y", n.Y, pl.Origin.Y), ("z", n.Z, pl.Origin.Z)):
                if abs(c) > 0.999: lv[key].append(val)
    return lv

def _level_points(levels, wax, vec, T, geos, horiz, box, tol):
    """Levels of world axis wax inside the drawing box that the drawing really shows as an edge-on line,
    as points for extension lines (lowest point for widths, leftmost for heights). [] if the view axis is
    not a world axis or nothing shows."""
    if max(abs(vec.X), abs(vec.Y), abs(vec.Z)) < 0.999: return []
    x0, y0, x1, y1 = box
    lo, hi = (x0, x1) if horiz else (y0, y1)
    vals = []
    for w in levels.get(wax, []):
        p = rg.Point3d(w if wax == "x" else 0, w if wax == "y" else 0, w if wax == "z" else 0)
        p.Transform(T)
        vals.append(p.X if horiz else p.Y)
    vals = [v for v in _cluster_vals(vals, tol) if lo + tol < v < hi - tol]
    out = []
    for v in vals:
        pts = []
        for cv in geos:
            if cv is None or not cv.IsLinear(tol): continue
            a, b = cv.PointAtStart, cv.PointAtEnd
            if horiz and abs(a.X - b.X) <= tol and abs(a.X - v) <= tol and abs(a.Y - b.Y) > tol: pts += [a, b]
            if not horiz and abs(a.Y - b.Y) <= tol and abs(a.Y - v) <= tol and abs(a.X - b.X) > tol: pts += [a, b]
        if pts:
            # both ends of the edge-on line: the chain goes on the side the lines reach (below/left or above/right)
            qa = min(pts, key=lambda p: p.Y) if horiz else min(pts, key=lambda p: p.X)
            qb = max(pts, key=lambda p: p.Y) if horiz else max(pts, key=lambda p: p.X)
            out.append((rg.Point3d(v, qa.Y, 0), rg.Point3d(v, qb.Y, 0)) if horiz
                       else (rg.Point3d(qa.X, v, 0), rg.Point3d(qb.X, v, 0)))
    return out

def _chain(pts, horiz, off, dst, attr, th, aux=False, first_out=False, dec=1, merge=False, away=-1.0):
    """Chained dimensions through pts on the line y=off (horiz) or x=off.
    aux=True: the longest segment is shown as an auxiliary '(...)' whose value is the overall size minus the other
    ROUNDED segments, so the chain always adds up to the overall size as printed.
    merge=True: neighbouring segments too short for their text are joined into one (35 | 20 | 35 -> 90): a run of
    tiny values can't be read in a chain; the detail belongs in a detail view or a dimension on request.
    A single short segment gets dots instead of arrows and its text outside: past the end of the chain for the
    first/last segment, otherwise beside its own segment (away = side of the line away from the drawing, -1 or +1).
    Returns the number of dimensions (_chain.merged = how many points were dropped)."""
    pts = list(pts)
    def lengths(pp):
        return [abs(b.X - a.X) if horiz else abs(b.Y - a.Y) for a, b in zip(pp[:-1], pp[1:])]
    def shorts(pp):
        return [L < _text_len(len(_fmt(L, dec)) + 2, th) for L in lengths(pp)]
    _chain.merged = 0
    if merge:
        while len(pts) > 2:
            sh = shorts(pts)
            # only inside the chain: the first and last segments put their text past the end, where it always fits
            # (joining 40 | 50 at the end of a table reads as a 90 wide leg)
            j = next((i for i in range(1, len(sh) - 2) if sh[i] and sh[i + 1]), None)
            if j is None: break
            del pts[j + 1]; _chain.merged += 1          # the point between two short segments goes
    segs = list(zip(pts[:-1], pts[1:]))
    n = len(segs)
    lens = lengths(pts)
    aux_i = lens.index(max(lens)) if (aux and n > 1) else None
    texts = [None] * n
    if aux_i is not None:
        total = sum(lens)
        rest = sum(round(L, dec) for i, L in enumerate(lens) if i != aux_i)
        texts[aux_i] = u"(" + _fmt(round(total, dec) - rest, dec) + u")"
    nch = [len(texts[i]) if texts[i] else len(_fmt(L, dec)) for i, L in enumerate(lens)]
    short = [lens[i] < _text_len(nch[i], th) for i in range(n)]
    tight = None
    run = 0          # position inside a run of consecutive short segments (inside the chain)
    _chain.extra = 0  # extra rows this chain needs below it (a long run of short texts uses a second level)
    for i, (a, b) in enumerate(segs):
        style = dst; text_at = None
        if short[i]:
            if tight is None: tight = _tight_style(dst.Name)
            style = tight
            lo = min(a.X, b.X) if horiz else min(a.Y, b.Y)
            hi = max(a.X, b.X) if horiz else max(a.Y, b.Y)
            w = nch[i] * 0.75 * th
            first, last = (i == 0), (i == n - 1)
            if (first or last) and not (first and last and n > 1):
                # end of the chain: text continues past the end, where there is no other dimension line
                c = (lo - 0.6 * th - w / 2.0) if (first and (n > 1 or first_out)) else (hi + 0.6 * th + w / 2.0)
                o = off; run = 0
            else:
                # inside the chain: text beside its own segment, off the line. Consecutive short segments take
                # turns: away from the drawing, towards it, then one level further on each side, and so on,
                # so their texts never touch however many there are in a row
                c = (lo + hi) / 2.0
                # first towards the drawing: on the outer side the text would sit right beside the overall size of
                # the next row and read as one number with it ("795 50")
                level = run // 2
                sign = -away if run % 2 == 0 else away
                o = off + sign * (1.1 + 1.2 * level) * th
                if sign == away: _chain.extra = max(_chain.extra, level + 1)
                run += 1
            text_at = rg.Point3d(c, o, 0) if horiz else rg.Point3d(o, c, 0)
        else:
            run = 0
        _lin_dim(a, b, horiz, off, style, attr(), texts[i], text_at)
    return n

def _ordinates(ref, pts, horiz, off, dst, attr, th):
    """Ordinate dimensions: '0' at the reference edge and one value per point, all ending on the line y=off
    (horiz, values along X) or x=off. Leaders of values closer than a text height are spread out with a kink.
    Returns the number of dimensions."""
    plane = rg.Plane.WorldXY
    d = rg.OrdinateDimension.MeasuredDirection.Xaxis if horiz else rg.OrdinateDimension.MeasuredDirection.Yaxis
    allp = [ref] + sorted(pts, key=lambda p: p.X if horiz else p.Y)
    coords = [p.X if horiz else p.Y for p in allp]
    gap = th * 1.5
    spread = []
    for c in coords:   # text positions along the row, at least one text height and a half apart
        spread.append(max(c, spread[-1] + gap) if spread else c)
    shift = (spread[-1] - coords[-1]) / 2.0   # centre the spread on the real positions
    spread = [s - shift if len(spread) > 1 and spread[-1] > coords[-1] else s for s in spread]
    n = 0
    for p, s in zip(allp, spread):
        depth = abs((p.Y if horiz else p.X) - off)
        lp = rg.Point3d(s, off, 0) if horiz else rg.Point3d(off, s, 0)
        k1 = depth - 2.0 * th if abs(s - (p.X if horiz else p.Y)) > 1e-6 else 0.0
        try:
            od = rg.OrdinateDimension.Create(dst, plane, d, ref, p, lp, max(k1, 0.0), th * 0.8 if k1 > 0 else 0.0)
        except Exception as e:
            log("ordinate: %s" % e); od = None
        if od is None: continue
        oid = sc.doc.Objects.Add(od, attr())
        if oid == System.Guid.Empty: continue
        _NEW_DIMS.append(oid); n += 1
    return n

def _cluster_vals(vals, tol):
    out = []
    for v in sorted(vals):
        if not out or v - out[-1] > tol: out.append(v)
    return out

def _place_radial(dst, full, r, cands, box, th, attr, txt, view_ids, draw):
    """Diameter/radius dimension with its text where it touches nothing. cands: (direction, point on the circle,
    centre) in order of preference. Tried one by one; the first whose text and leader are free wins (else the
    first one). Returns the id."""
    typ = rg.AnnotationType.Diameter if full else rg.AnnotationType.Radius
    # leader of each candidate, ranked by how many drawing lines it crosses, then by length: a leader that cuts
    # across the whole part reads worse than a text that sits a little tight
    def leader(dirv, rp, c2):
        lp_ = (c2 + dirv * (r * 0.4)) if (full and r >= th * 4.0) else _exit_point(rp, dirv, box, th * 2.0)
        a = rp + dirv * (0.05 * th)
        n_cross = sum(1 for s0, s1 in draw if _segs_cross(a, lp_, s0, s1))
        return n_cross, (lp_ - rp).Length
    # fewest drawing lines crossed first; on a tie keep the caller's order of preference (45 degrees first for
    # circles, shortest way out for arcs)
    # ...then by length in steps of 6 text heights (a clearly shorter leader wins, similar ones keep the order)
    scored = []
    for i_, c_ in enumerate(cands):
        n_, L_ = leader(*c_)
        scored.append((n_, int(L_ / (6.0 * th)), i_, c_))
    scored.sort(key=lambda s_: s_[:3])
    best = scored[0][0] if scored else 0
    cands = [s_[3] for s_ in scored if s_[0] <= best + 2]
    obst = [_dim_parts(o) for o in view_ids]
    osegs = [s for sg, rc in obst for s in sg] + draw
    orects = [q for sg, rc in obst for q in rc]
    m = 0.12 * th
    g2 = 0.35 * th
    # last resort: the same directions with the text beyond every dimension row already there
    pts_ = [p for s_ in osegs for p in s_]
    far_box = (min([box[0]] + [p.X for p in pts_]), min([box[1]] + [p.Y for p in pts_]),
               max([box[2]] + [p.X for p in pts_]), max([box[3]] + [p.Y for p in pts_]))
    trials = [(c_, False) for c_ in cands] + [(c_, True) for c_ in cands]
    keep, keep_score = None, None
    for (dirv, rp, c2), far in trials:
        # text just outside the drawing, reached from the point where the arrow lands (not from the centre, which
        # for a big arc can lie far away on the other side)
        if far:
            lp = _exit_point(rp, dirv, far_box, th * 1.5)
        else:
            lp = (c2 + dirv * (r * 0.4)) if (full and r >= th * 4.0) else _exit_point(rp, dirv, box, th * 2.0)
        dm = rg.RadialDimension.Create(dst, typ, rg.Plane.WorldXY, c2, rp, lp)
        if dm is None: continue
        oid = sc.doc.Objects.AddRadialDimension(dm, attr())
        rs.DimensionUserText(oid, txt)
        segs, rects = _dim_parts(oid)
        # clash score: lines through its text, texts it touches (x3), its own lines through other texts
        score = 0
        for q in rects:
            rr = (q[0] - m, q[1] - m, q[2] + m, q[3] + m)
            rt = (q[0] - g2, q[1] - g2, q[2] + g2, q[3] + g2)
            score += sum(1 for a, b in osegs if _seg_hits_rect(a, b, rr))
            score += 3 * sum(1 for o in orects if _rects_overlap(rt, o))
        grown = [(o[0] - g2, o[1] - g2, o[2] + g2, o[3] + g2) for o in orects]
        for a, b in segs:
            score += sum(1 for o in grown if _seg_hits_rect(a, b, o))
        if score == 0:
            if keep is not None: sc.doc.Objects.Delete(keep, True)
            return oid
        if keep_score is None or score < keep_score:   # nothing is free: keep the least crowded candidate
            if keep is not None: sc.doc.Objects.Delete(keep, True)
            keep, keep_score = oid, score
        else:
            sc.doc.Objects.Delete(oid, True)
    if keep is not None: log("radial %s: no free spot, least crowded kept" % txt)
    return keep

def _dimensions_features(keys, drs, boxes, params, redo, override, diam, positions, once, dims_layer):
    """Feature dimensions from the 3D model, job by job, in two passes:
    1) what every view shows: circles face-on, shafts lengthwise (silhouettes), planar levels edge-on;
    2) where each thing goes (STYLE dim_view_pref order), then draw:
    - holes / whole concave circles -> diameter in the view that shows them as circles, 'n x D' when repeated;
    - shafts / pins (convex) -> diameter across the silhouettes in the lengthwise view (turned parts), else face-on;
    - arcs (fillets, rounded ends, slot ends) -> 'n x R';
    - centres of holes and slot ends -> positions from the bottom-left reference edges (baseline or chain);
    - steps/thicknesses -> chain between planar faces, longest segment as auxiliary '(...)';
    - overall size of each world axis once, in the view that holds that axis' chain (skipped when an outer round
      diameter already gives it).
    Parts not aligned with the world axes only get diameters, radii and overall sizes (with a warning).
    Isometric views are never dimensioned."""
    tol_doc = sc.doc.ModelAbsoluteTolerance
    pref = STYLE.get("dim_view_pref") or []
    rank = lambda v: pref.index(v) if v in pref else len(pref)
    keys = sorted(keys, key=lambda k: (k[0], rank(k[1]), k[1]))
    li = sc.doc.Layers.FindByFullPath(dims_layer, -1)
    made = {"total": 0, "pos": 0, "diam": 0, "rad": 0, "step": 0, "merged": 0}
    texts = []
    skip_jobs = set()
    for job in set(k[0] for k in keys):
        jold = [o for kk in keys if kk[0] == job for o in drs[kk] if kind_of(o) == "dim" and not rs.GetUserText(o, MANUAL_TAG)]
        if jold:
            if redo: rs.DeleteObjects(jold)
            else:
                skip_jobs.add(job); log("dimensions of job %s already exist (redo=True to rebuild)" % job)
    if redo: drs = tagged()     # the deleted dimensions must not be looked up again
    for job in sorted(set(k[0] for k in keys) - skip_jobs):
        jkeys = [k for k in keys if k[0] == job]
        P = params[job]; th = P["text_h"]; dst = sc.doc.DimStyles.FindName(P["style"])
        tol = max(P["side"] * 0.004, tol_doc * 5)
        rowgap = th * 2.6
        # ---------- pass 1: what each view shows ----------
        V = {}; feats = []; levels = None; aligned = True; wext = None
        for k in jkeys:
            crv = [o for o in drs[k] if kind_of(o) == "curve"]
            geos = [rs.coercecurve(o) for o in crv]
            box = boxes[k]
            right, up, zax, d = frame(k[1])
            info = {"crv": crv, "geos": geos, "box": box, "T": None, "right": right, "up": up,
                    "ex": _extremes(geos, box, tol), "face": {}, "side": {}, "lev": {}}
            xv = _view_xform(job, k[1], crv)
            if xv is None:
                log("%s|%s: drawing does not line up with its 3D model -> overall size only" % k)
            else:
                T, breps = xv; info["T"] = T
                if levels is None:
                    feats = _round_features(breps, tol_doc)
                    levels = _planar_levels(breps, tol_doc)
                    # the two straight sides of a slot or of a rounded end (centre +- r, both planar faces) are
                    # given by the arc's centre and radius: chaining them too would repeat them (in every view)
                    for f in feats:
                        if f["full"] or not f["half"]: continue
                        for ai, key in enumerate("xyz"):
                            if abs(f["ax"][ai]) > 0.5: continue
                            c = f["c"][ai]; r = f["r"]
                            lv = levels[key]
                            if any(abs(v - (c - r)) <= tol for v in lv) and any(abs(v - (c + r)) <= tol for v in lv):
                                levels[key] = [v for v in lv if abs(v - (c - r)) > tol and abs(v - (c + r)) > tol]
                    aligned = _is_aligned(breps, tol_doc)
                    wext = rg.BoundingBox.Empty
                    for b in breps: wext.Union(b.GetBoundingBox(True))
                    log("features %s: %d round (%d whole, %d convex), planar levels x=%d y=%d z=%d%s"
                        % (job, len(feats), len([f for f in feats if f["full"]]), len([f for f in feats if f["convex"]]),
                           len(levels["x"]), len(levels["y"]), len(levels["z"]),
                           "" if aligned else " -- mostly NOT square to the world axes: hole positions skipped "
                           "(rotate the part square to the views for full dimensions)"))
                for i, f in enumerate(feats):
                    c2 = rg.Point3d(f["c"]); c2.Transform(T); c2 = rg.Point3d(c2.X, c2.Y, 0)
                    if abs(f["ax"] * d) > 0.999:
                        hits = _match_circle(geos, c2, f["r"], tol)
                        if hits: info["face"][i] = (c2, hits)
                    elif abs(f["ax"] * d) < 1e-3 and f["full"] and f["convex"]:
                        a2 = rg.Vector3d(f["ax"]); a2.Transform(T); a2.Z = 0
                        if a2.Length < 1e-9: continue
                        a2.Unitize()
                        if abs(a2.X) > 0.999 or abs(a2.Y) > 0.999:
                            perp = rg.Vector3d(-a2.Y, a2.X, 0)
                            n_sil = 0
                            for cv in geos:   # silhouettes: lines parallel to the axis at distance r
                                if cv is None or not cv.IsLinear(tol): continue
                                s, e = cv.PointAtStart, cv.PointAtEnd
                                v = e - s
                                if v.Length < tol or abs(abs(v * a2) - v.Length) > tol: continue
                                if abs(abs((s - c2) * perp) - f["r"]) <= tol: n_sil += 1
                            if n_sil >= 2: info["side"][i] = (c2, perp)
                # steps come only from faces square to the world axes, so they stay valid on mostly slanted parts
                # (a chair with tilted slats still has square legs and arms)
                for horiz, vec in ((True, right), (False, up)):
                    wax = _world_axis(vec)
                    info["lev"][wax] = _level_points(levels, wax, vec, T, geos, horiz, box, tol)
            V[k] = info
        # ---------- pass 2: where everything goes ----------
        home = {}
        for i, f in enumerate(feats):
            # a shaft or pin (convex, at least as long as its radius) reads best lengthwise; a disc (a knob rosette,
            # a washer, a round foot) is dimensioned face-on like a hole
            shaft = f["full"] and f["convex"] and f["length"] >= f["r"]
            order = ("side", "face") if shaft else ("face",)
            for mode in order:
                for k in jkeys:
                    if i in V[k][mode]: home[i] = (k, mode); break
                if i in home: break
        chain_home = {}; total_home = {}
        for k in jkeys:
            for vec in (V[k]["right"], V[k]["up"]):
                wax = _world_axis(vec)
                if max(abs(vec.X), abs(vec.Y), abs(vec.Z)) < 0.999: continue
                if wax not in chain_home and V[k]["lev"].get(wax): chain_home[wax] = k
                if wax not in total_home: total_home[wax] = k
        for wax, k in chain_home.items(): total_home[wax] = k
        covered = set()   # world axes whose overall size is already an outer round diameter
        if wext is not None:
            for i, (k, mode) in home.items():
                f = feats[i]
                if not (f["full"] and f["convex"]): continue
                ai = "xyz".index(_world_axis(f["ax"]))
                others = [a for a in range(3) if a != ai]
                if all(abs(2 * f["r"] - (wext.Max[a] - wext.Min[a])) <= tol for a in others):
                    covered |= set("xyz"[a] for a in others)
        # ---------- centre lines (before the dimensions, which then avoid them) ----------
        cl = STYLE.get("center_lines", "technical")
        aux_ids = {}
        if cl is True or (cl == "technical" and STYLE.get("dim_mode") == "technical"):
            aux_ids = _center_lines_job(job, jkeys, V, feats, th)
        else:
            old_c = [o for kk in jkeys for o in (tagged().get(kk) or []) if rs.GetUserText(o, AUX_TAG) == "center"]
            if old_c: rs.DeleteObjects(old_c)
        drs_now = tagged()
        for kk in jkeys:   # hidden lines already drawn count as obstacles too
            aux_ids[kk] = list(aux_ids.get(kk, [])) + [o for o in (drs_now.get(kk) or []) if rs.GetUserText(o, AUX_TAG) == "hidden"]
        # ---------- pass 3: draw ----------
        for k in jkeys:
            view = k[1]
            I = V[k]; x0, y0, x1, y1 = I["box"]; geos = I["geos"]; ex = I["ex"]
            tagtxt = "%s|%s" % k
            attr = lambda: _dim_attr(li, tagtxt)
            first_new = len(_NEW_DIMS)
            draw = []
            for cv in geos: draw += _segments(cv)
            for o in aux_ids.get(k, []): draw += _segments(rs.coercecurve(o))
            cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            here = [(i,) + I["face"][i] for i, (kk, mode) in home.items() if kk == k and mode == "face"]
            # shafts / pins lengthwise: diameter across the two silhouettes, on the part at mid length
            sides = []   # equal shafts landing on the same spot of this view (behind each other) -> one 'n x' dimension
            for i, (kk, mode) in sorted(home.items()):
                if kk != k or mode != "side": continue
                c2, perp = I["side"][i]; r = feats[i]["r"]
                for s_ in sides:
                    if abs(s_[2] - r) <= tol and (s_[0] - c2).Length <= tol: s_[3] += 1; break
                else:
                    sides.append([c2, perp, r, 1])
            for c2, perp, r, n in sides:
                p1, p2 = c2 + perp * r, c2 - perp * r
                txt = (u"%d%s " % (n, TIMES_SIGN) if n > 1 else u"") + DIAMETER_SIGN + u"<>"
                if abs(perp.Y) > 0.999:
                    _lin_dim(rg.Point3d(c2.X, min(p1.Y, p2.Y), 0), rg.Point3d(c2.X, max(p1.Y, p2.Y), 0), False, c2.X, dst, attr(), txt)
                else:
                    _lin_dim(rg.Point3d(min(p1.X, p2.X), c2.Y, 0), rg.Point3d(max(p1.X, p2.X), c2.Y, 0), True, c2.Y, dst, attr(), txt)
                texts.append(u"%s:%s%g" % (view, DIAMETER_SIGN, round(2 * r, 3)))
                made["diam"] += 1
            # positions: centres of holes and of half-or-more arcs (slot ends) dimensioned face-on in this view
            pts = []
            if aligned:
                outer = [it[1] for it in here if feats[it[0]]["full"]
                         and abs(2 * feats[it[0]]["r"] - (x1 - x0)) <= tol and abs(2 * feats[it[0]]["r"] - (y1 - y0)) <= tol]
                for it in here:
                    f = feats[it[0]]
                    if not (f["full"] or f["half"]): continue
                    if any((it[1] - o).Length <= tol for o in outer): continue   # centre of a round outline: no position
                    pts.append(it[1])
            xs = [v for v in _cluster_vals([p.X for p in pts], tol) if abs(v - x0) > tol and abs(v - x1) > tol]
            ys = [v for v in _cluster_vals([p.Y for p in pts], tol) if abs(v - y0) > tol and abs(v - y1) > tol]
            at_x = lambda v: [p for p in pts if abs(p.X - v) <= tol][0]
            at_y = lambda v: [p for p in pts if abs(p.Y - v) <= tol][0]
            aw, ah = _world_axis(I["right"]), _world_axis(I["up"])
            dec = P["dec"]
            for horiz, wax, hv, at, p_lo, p_hi, q_lo, q_hi, wh in (
                    (True, aw, xs, at_x, ex["L"], ex["R"], ex["LT"], ex["RT"], "w"),
                    (False, ah, ys, at_y, ex["B"], ex["T"], ex["BR"], ex["TR"], "h")):
                base = y0 if horiz else x0
                off = lambda rr: base - (P["off1"] + rr * rowgap)
                row = 0
                lev = I["lev"].get(wax) if chain_home.get(wax) == k else None
                if lev:
                    # the chain goes on the side its edge-on lines reach: a slot cut down from the top is dimensioned
                    # above the drawing, so its extension lines don't run through the solid part
                    if horiz:
                        near = sum(a.Y - y0 for a, b in lev); far = sum(y1 - b.Y for a, b in lev)
                    else:
                        near = sum(a.X - x0 for a, b in lev); far = sum(x1 - b.X for a, b in lev)
                    if far < 0.5 * near:
                        top = (y1 if horiz else x1) + P["off1"]
                        made["step"] += _chain([q_lo] + [b for a, b in lev] + [q_hi], horiz, top, dst, attr, th,
                                               aux=True, dec=dec, merge=True, away=1.0)
                    else:
                        made["step"] += _chain([p_lo] + [a for a, b in lev] + [p_hi], horiz, off(row), dst, attr, th,
                                               aux=True, dec=dec, merge=True)
                        row += 1 + _chain.extra   # room for a second level of short texts
                    made["merged"] += _chain.merged
                if hv:
                    if positions == "baseline" and len(hv) > STYLE.get("dim_ordinate_after", 4):
                        # many holes on one axis: ordinate dimensions (one row, every value from the same 0)
                        made["pos"] += _ordinates(p_lo, [at(v) for v in hv], horiz, off(row), dst, attr, th)
                        row += 2   # ordinate texts stand across the row: leave room for them
                    elif positions == "chain":
                        made["pos"] += _chain([p_lo] + [at(v) for v in hv], horiz, off(row), dst, attr, th, dec=dec)
                        row += 1
                    else:
                        for v in hv:
                            made["pos"] += _chain([p_lo, at(v)], horiz, off(row), dst, attr, th, first_out=True, dec=dec)
                            row += 1
                want_t = (not once) or (total_home.get(wax) == k and wax not in covered)
                if want_t and not aligned:
                    # a part turned in plan: the box of the drawing is not a real length of the part
                    log("%s|%s: no overall %s, the part is not square to the view" % (job, view, wh)); want_t = False
                if want_t:
                    t = override.get((job, view, wh)) or (DIAMETER_SIGN + "<>" if diam.get((job, view, wh)) else None)
                    L = abs(p_hi.X - p_lo.X) if horiz else abs(p_hi.Y - p_lo.Y)
                    if not t and L < _text_len(len(_fmt(L, dec)), th):
                        _chain([p_lo, p_hi], horiz, off(row), dst, attr, th, dec=dec)   # a thin part: text outside
                    else:
                        _lin_dim(p_lo, p_hi, horiz, off(row), dst, attr(), t)
                    made["total"] += 1
            # diameters / radii seen face-on: one per kind and size, placed AFTER the rows so they avoid them
            groups = []
            for it in here:
                f = feats[it[0]]
                for g in groups:
                    if g[0] == f["full"] and abs(g[1] - f["r"]) <= tol: g[2].append(it); break
                else:
                    groups.append([f["full"], f["r"], [it]])
            for full, r, items in groups:
                items = sorted(items, key=lambda it: -((it[1].X - cx) + 1.01 * (it[1].Y - cy)))
                cands = []
                if full:
                    c2 = items[0][1]
                    sx = 1.0 if c2.X >= cx - tol else -1.0
                    for ang in (45, 60, 30, 75, 15, 135, 120, 150, 105, 315, 330, 300, 225):
                        a = math.radians(ang if sx > 0 else 180 - ang)
                        dv = rg.Vector3d(math.cos(a), math.sin(a), 0)
                        cands.append((dv, c2 + dv * r, c2))
                else:
                    # an arc: the leader must land on it, so try each arc's midpoint, leaving on either side of the
                    # arc (a big concave arc has its centre outside: "outwards" from the centre crosses the whole
                    # drawing), shortest way out of the drawing first
                    for it in items:
                        cv_ = it[2][0][0]
                        # several landing points along the arc (concentric arcs, e.g. the inner and outer radius of
                        # a bent tube, would otherwise put their texts on top of each other)
                        for tt in (0.5, 0.3, 0.7, 0.15, 0.85):
                            mp = cv_.PointAtNormalizedLength(tt)
                            dv = mp - it[1]; dv.Z = 0
                            if dv.Length < tol: continue
                            dv.Unitize()
                            for d_ in (dv, -dv):
                                cands.append((d_, mp, it[1]))
                    cands.sort(key=lambda c_: (_exit_point(c_[1], c_[0], I["box"], th * 2.0) - c_[1]).Length)
                if not cands: continue
                n = len(items)
                txt = (u"%d%s " % (n, TIMES_SIGN) if n > 1 else u"") + (DIAMETER_SIGN if full else u"R") + u"<>"
                oid = _place_radial(dst, full, r, cands, I["box"], th, attr, txt, _NEW_DIMS[first_new:], draw)
                if oid is None: continue
                _NEW_DIMS.append(oid)
                texts.append(u"%s:%s" % (view, rs.DimensionText(oid)))
                made["diam" if full else "rad"] += 1
            _declutter(_NEW_DIMS[first_new:], I["crv"] + aux_ids.get(k, []), th)
        # dimensions added on request: placed again, outside the rows just rebuilt
        manual = [o for kk in jkeys for o in (tagged().get(kk) or []) if kind_of(o) == "dim" and rs.GetUserText(o, MANUAL_TAG)]
        specs = []
        for o in manual:
            specs.append(rs.GetUserText(o, MANUAL_TAG)); rs.DeleteObject(o)
        for sp in specs:
            try:
                import ast
                args = ast.literal_eval(sp)
            except Exception:
                args = None
            if not isinstance(args, tuple) or len(args) != 8:
                log("on-request dimension with an old record (%s): add it again with add_dimension()" % sp); continue
            try:
                _add_dimension(*args)
            except Exception as e:
                log("on-request dimension %s could not be placed again: %s" % (sp, e))
    sc.doc.Views.Redraw()
    log("feature dimensions: overall=%d steps=%d positions=%d diameters=%d radii=%d (positions=%s once=%s) %s"
        % (made["total"], made["step"], made["pos"], made["diam"], made["rad"], positions, once, "; ".join(texts)))
    if made["merged"]:
        log("chains: %d tiny steps joined with their neighbours (too short to read one by one); offer them as "
            "dimensions on request or in a larger-scale detail" % made["merged"])

# ---- centre lines and hidden lines (ISO 128-2: 04.1 long dash dot, 02.1 dashed) ----
def _linetype_index(name, pattern_mm):
    """Index of the skill's own linetype (created once from a paper pattern in mm)."""
    lts = sc.doc.Linetypes
    lt = lts.FindName(name)
    # FindName returns the default Continuous linetype (index -1) for an unknown name, not None
    if lt is not None and lt.Index >= 0 and lt.Name == name: return lt.Index
    lt = rdo.Linetype()
    lt.Name = name
    s = _mm_scale()
    for j, L in enumerate(pattern_mm):
        lt.AppendSegment(L * s, j % 2 == 0)
    return lts.Add(lt)

def _aux_layer(key, ltname, pattern):
    """Layer index of the centre / hidden lines layer, with its linetype set."""
    _ensure_layers()
    li = sc.doc.Layers.FindByFullPath(layer_path(key), -1)
    lti = _linetype_index(ltname, pattern)
    lay = sc.doc.Layers[li]
    if lay.LinetypeIndex != lti:
        lay.LinetypeIndex = lti; lay.CommitChanges()
    return li

def _aux_attr(li, job, view, kind, pattern_scale):
    a = rdo.ObjectAttributes()
    a.LayerIndex = li
    a.SetUserString(TAG, "%s|%s" % (job, view))
    a.SetUserString(AUX_TAG, kind)
    try: a.LinetypePatternScale = pattern_scale      # dashes print at their paper length at the drawing's scale
    except Exception: pass
    return a

def _paper_factor(th):
    """Model units per paper mm, from the dimension text height (it is STYLE sheet_text_mm on paper)."""
    return th / (STYLE.get("sheet_text_mm", 3.5) * _mm_scale())

def _center_lines_job(job, jkeys, V, feats, th):
    """Centre lines of one job: a cross on every whole circle seen face-on (one per centre, the size of the biggest
    circle there) and one axis line per straight axis lengthwise (shafts and pins; holes too when the view shows hidden
    lines), running 3 mm (paper) past the part. Returns {view key: [ids]}."""
    old = [o for k in jkeys for o in (tagged().get(k) or []) if rs.GetUserText(o, AUX_TAG) == "center"]
    if old: rs.DeleteObjects(old)
    li = _aux_layer("center", "TD Center", STYLE["center_pattern"])
    pf = _paper_factor(th)
    ov = STYLE.get("center_overshoot_mm", 3.0) * _mm_scale() * pf
    tol = max(th * 0.05, sc.doc.ModelAbsoluteTolerance * 5)
    out = {}
    drs = tagged()
    for k in jkeys:
        I = V[k]; T = I["T"]
        if T is None: continue
        right, up, zax, d = frame(k[1])
        hidden_here = any(rs.GetUserText(o, AUX_TAG) == "hidden" for o in (drs.get(k) or []))
        ids = []
        # crosses: one per centre (concentric circles share it)
        centres = []
        for i, (c2, hits) in I["face"].items():
            f = feats[i]
            if not f["full"]: continue
            for cc in centres:
                if (cc[0] - c2).Length <= tol: cc[1] = max(cc[1], f["r"]); break
            else:
                centres.append([c2, f["r"]])
        for c2, r in centres:
            # four arms drawn from the centre outwards: the pattern starts with a long dash, so the lines cross
            # on long dashes (ISO 128-2), not in a gap
            L = r + ov
            c0 = rg.Point3d(c2.X, c2.Y, 0)
            for vx, vy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ids.append(sc.doc.Objects.AddLine(rg.Line(c0, rg.Point3d(c2.X + vx * L, c2.Y + vy * L, 0)),
                                                  _aux_attr(li, job, k[1], "center", pf)))
        # axes lengthwise, joined along one line (a stepped shaft gets one axis)
        axes = []
        for i, f in enumerate(feats):
            if not f["full"] or abs(f["ax"] * d) > 1e-3: continue
            if not ((f["convex"] and i in I["side"]) or hidden_here): continue
            p1 = f["c"] - f["ax"] * (f["length"] / 2.0); p2 = f["c"] + f["ax"] * (f["length"] / 2.0)
            p1 = rg.Point3d(p1); p1.Transform(T); p2 = rg.Point3d(p2); p2.Transform(T)
            p1 = rg.Point3d(p1.X, p1.Y, 0); p2 = rg.Point3d(p2.X, p2.Y, 0)
            dv = p2 - p1
            if dv.Length < tol: continue
            dv.Unitize()
            if dv.X < -1e-9 or (abs(dv.X) < 1e-9 and dv.Y < 0): dv.Reverse()
            nrm = rg.Vector3d(-dv.Y, dv.X, 0)
            off = rg.Vector3d(p1) * nrm
            t1, t2 = sorted((rg.Vector3d(p1) * dv, rg.Vector3d(p2) * dv))
            for ax_ in axes:
                if abs(ax_[0] * dv) > 0.9999 and abs(ax_[1] - off) <= tol and t1 <= ax_[3] + tol and t2 >= ax_[2] - tol:
                    ax_[2] = min(ax_[2], t1); ax_[3] = max(ax_[3], t2); break
            else:
                axes.append([dv, off, t1, t2])
        for dv, off, t1, t2 in axes:
            nrm = rg.Vector3d(-dv.Y, dv.X, 0)
            base = rg.Point3d(0, 0, 0) + nrm * off
            a_ = base + dv * (t1 - ov); b_ = base + dv * (t2 + ov); m_ = base + dv * ((t1 + t2) / 2.0)
            for e_ in (a_, b_):     # two halves from the middle outwards: symmetric dashes
                ids.append(sc.doc.Objects.AddLine(rg.Line(m_, e_), _aux_attr(li, job, k[1], "center", pf)))
        out[k] = ids
    return out

def _break_at_texts(line_ids, dim_ids, gap):
    """Interrupt straight centre lines where a dimension text sits on them (ISO 128-2: lines never cross text).
    Returns the ids that remain."""
    rects = []
    for d_ in dim_ids:
        ro = sc.doc.Objects.FindId(d_)
        if ro is None: continue
        r = _text_rect(d_, ro.Geometry)
        if r: rects.append((r[0] - gap, r[1] - gap, r[2] + gap, r[3] + gap))
    if not rects: return list(line_ids)
    keep = []
    for o in line_ids:
        ro = sc.doc.Objects.FindId(o)
        if ro is None or not isinstance(ro.Geometry, rg.LineCurve): keep.append(o); continue
        a, b = ro.Geometry.PointAtStart, ro.Geometry.PointAtEnd
        dx, dy = b.X - a.X, b.Y - a.Y
        cuts = []
        for r in rects:     # parameter interval of the line inside each rectangle (Liang-Barsky)
            t0, t1 = 0.0, 1.0; ok = True
            for p_, q_ in ((-dx, a.X - r[0]), (dx, r[2] - a.X), (-dy, a.Y - r[1]), (dy, r[3] - a.Y)):
                if abs(p_) < 1e-12:
                    if q_ < 0: ok = False; break
                else:
                    t = q_ / p_
                    if p_ < 0: t0 = max(t0, t)
                    else: t1 = min(t1, t)
            if ok and t0 < t1: cuts.append((t0, t1))
        if not cuts: keep.append(o); continue
        cuts.sort()
        pieces = []; t = 0.0
        for c0, c1 in cuts:
            if c0 > t: pieces.append((t, c0))
            t = max(t, c1)
        if t < 1.0: pieces.append((t, 1.0))
        attr = ro.Attributes.Duplicate()
        L = math.hypot(dx, dy)
        for p0, p1 in pieces:
            if (p1 - p0) * L < gap: continue
            pa = rg.Point3d(a.X + dx * p0, a.Y + dy * p0, 0); pb = rg.Point3d(a.X + dx * p1, a.Y + dy * p1, 0)
            keep.append(sc.doc.Objects.AddLine(rg.Line(pa, pb), attr))
        sc.doc.Objects.Delete(o, True)
    return keep

def _hld_view(k, crv):
    """Rhino's hidden line engine for one drawing (tangent edges left out), moved onto the drawing.
    Returns (visible curves, hidden curves) in drawing coordinates, or a reason string when it can't."""
    xv = _view_xform(k[0], k[1], crv)
    if xv is None: return "drawing does not line up with the model"
    T, breps = xv
    right, up, zax, d = frame(k[1])
    bb = rg.BoundingBox.Empty
    for b in breps: bb.Union(b.GetBoundingBox(True))
    c = bb.Center; R = bb.Diagonal.Length
    vpi = Rhino.DocObjects.ViewportInfo()
    vpi.ChangeToParallelProjection(True)
    vpi.SetCameraLocation(c - d * (2 * R)); vpi.SetCameraDirection(d); vpi.SetCameraUp(up)
    vpi.SetFrustum(-R, R, -R, R, 0.1 * R, 5 * R)
    p = rg.HiddenLineDrawingParameters()
    p.AbsoluteTolerance = sc.doc.ModelAbsoluteTolerance
    p.IncludeTangentEdges = False
    p.IncludeHiddenCurves = True
    p.SetViewport(vpi)
    for b in breps: p.AddGeometry(b, rg.Transform.Identity, None)
    hld = rg.HiddenLineDrawing.Compute(p, True)
    if hld is None: return "Rhino could not compute it"
    vb = rg.BoundingBox.Empty; vis = []; hid = []
    for seg in hld.Segments:
        cg = seg.CurveGeometry
        if cg is None: continue
        if seg.SegmentVisibility == rg.HiddenLineDrawingSegment.Visibility.Visible:
            vb.Union(cg.GetBoundingBox(True)); vis.append(cg.DuplicateCurve())
        elif seg.SegmentVisibility == rg.HiddenLineDrawingSegment.Visibility.Hidden:
            hid.append(cg.DuplicateCurve())
    db = bbox(crv)
    if not vb.IsValid or abs((vb.Max.X - vb.Min.X) - (db[2] - db[0])) > 2 * _mm_scale():
        return "projection does not match the drawing"
    mv = rg.Transform.Translation(db[0] - vb.Min.X, db[1] - vb.Min.Y, 0) * rg.Transform.PlanarProjection(rg.Plane.WorldXY)
    for cg in vis + hid: cg.Transform(mv)
    return vis, hid

def _hidden_lines(job, views, redo, th_hint):
    """Hidden edges of the given views (default: every orthographic view of the job, or of every job) as dashed thin
    lines on 'Hidden Lines', computed with Rhino's hidden line engine and placed on the existing drawings."""
    drs = tagged()
    keys = sorted(k for k in drs.keys() if (job is None or k[0] == job) and not k[1].startswith("iso")
                  and (not views or k[1] in views))
    li = _aux_layer("hidden", "TD Hidden", STYLE["hidden_pattern"])
    made = {}
    for k in keys:
        old = [o for o in drs[k] if rs.GetUserText(o, AUX_TAG) == "hidden"]
        if old:
            if not redo: log("hidden lines %s|%s already exist (redo=True)" % k); continue
            rs.DeleteObjects(old)
        crv = [o for o in drs[k] if o not in old and kind_of(o) == "curve"]
        res = _hld_view(k, crv)
        if isinstance(res, str): log("hidden lines %s|%s: %s" % (k[0], k[1], res)); continue
        hid = res[1]
        dims_ = [o for o in drs[k] if o not in old and kind_of(o) == "dim"]
        th = th_hint
        if dims_:
            st_ = sc.doc.DimStyles.FindId(sc.doc.Objects.FindId(dims_[0]).Geometry.DimensionStyleId)
            th = st_.TextHeight * (st_.DimensionScale or 1.0)
        pf = _paper_factor(th) if th else 1.0
        n = 0
        for cg in hid:
            if cg.GetLength() < 0.5 * _mm_scale() * pf: continue
            sc.doc.Objects.AddCurve(cg, _aux_attr(li, k[0], k[1], "hidden", pf)); n += 1
        made["%s|%s" % k] = n
    sc.doc.Views.Redraw()
    log("hidden lines: %s" % made)

def _edge_weights(keys, technical):
    """ISO 128: every visible edge is a thick line, tangent edges (where a fillet meets a flat face) stay thin.
    technical=True: Make2D curves that lie on a real visible edge (Rhino's hidden line engine without tangent edges)
    go to 'Visible Edges' (as thick as the outline); the rest stay on 'Lines'. technical=False: all back to 'Lines'."""
    _ensure_layers()
    lines_li = sc.doc.Layers.FindByFullPath(layer_path("lines"), -1)
    edges_li = sc.doc.Layers.FindByFullPath(layer_path("edges"), -1)
    drs = tagged()
    n_thick = n_thin = 0
    for k in keys:
        crv = [o for o in (drs.get(k) or []) if kind_of(o) == "curve" and not rs.GetUserText(o, PERIM_TAG)]
        if not crv: continue
        if not technical:
            for o in crv:
                ro = sc.doc.Objects.FindId(o)
                if ro.Attributes.LayerIndex == edges_li: rs.ObjectLayer(o, layer_path("lines"))
            continue
        res = _hld_view(k, crv)
        if isinstance(res, str): log("edges %s|%s: %s (all lines left thin)" % (k[0], k[1], res)); continue
        vis = res[0]
        boxes = [(cg, cg.GetBoundingBox(True)) for cg in vis]
        tol = max(0.15 * _mm_scale(), sc.doc.ModelAbsoluteTolerance * 10)
        for o in crv:
            g = rs.coercecurve(o)
            ts = g.DivideByCount(4, True) or [g.Domain.Mid]
            pts = [g.PointAt(t) for t in ts]
            real = True
            for pt in pts:   # every sample must lie on some visible edge
                hit = False
                for cg, b in boxes:
                    if pt.X < b.Min.X - tol or pt.X > b.Max.X + tol or pt.Y < b.Min.Y - tol or pt.Y > b.Max.Y + tol: continue
                    ok, t = cg.ClosestPoint(pt)
                    if ok and cg.PointAt(t).DistanceTo(pt) <= tol: hit = True; break
                if not hit: real = False; break
            li = edges_li if real else lines_li
            if sc.doc.Objects.FindId(o).Attributes.LayerIndex != li:
                rs.ObjectLayer(o, layer_path("edges") if real else layer_path("lines"))
            if real: n_thick += 1
            else: n_thin += 1
    if technical: log("edges: %d visible edges thick, %d tangent/other lines thin" % (n_thick, n_thin))

# ---- sheet: ISO paper at a standard scale, first-angle layout, title block, view titles ----
PAPER = {"A4": (297.0, 210.0), "A3": (420.0, 297.0), "A2": (594.0, 420.0), "A1": (841.0, 594.0), "A0": (1189.0, 841.0)}
SCALES = [0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0, 100.0, 200.0, 500.0]   # model mm per paper mm (ISO 5455)

def _scale_label(f):
    return ("1:%g" % f) if f >= 1 else ("%g:1" % (1.0 / f))

def _sheet_text(txt, pt, h, layer_index, job, just="BottomLeft"):
    te = rg.TextEntity()
    te.Plane = rg.Plane(pt, rg.Vector3d.XAxis, rg.Vector3d.YAxis)
    te.PlainText = txt
    te.TextHeight = h
    try: te.DimensionScale = 1.0
    except Exception: pass
    te.Justification = getattr(rg.TextJustification, just)
    a = rdo.ObjectAttributes(); a.LayerIndex = layer_index; a.SetUserString(SHEET_TAG, job)
    return sc.doc.Objects.AddText(te, a)

def _sheet_curve(crv, layer_index, job):
    a = rdo.ObjectAttributes(); a.LayerIndex = layer_index; a.SetUserString(SHEET_TAG, job)
    return sc.doc.Objects.AddCurve(crv, a)

def _rect(x0, y0, x1, y1):
    return rg.PolylineCurve([rg.Point3d(x0, y0, 0), rg.Point3d(x1, y0, 0), rg.Point3d(x1, y1, 0),
                             rg.Point3d(x0, y1, 0), rg.Point3d(x0, y0, 0)])

def _projection_symbol(cx, cy, u, li, job):
    """ISO 5456-2 first-angle symbol, u = paper mm in model units: the truncated cone seen from the front
    (big end on the left) and, to its RIGHT, the same cone seen from the left (two concentric circles)."""
    D, d, L, gap = 8.0 * u, 4.0 * u, 9.6 * u, 3.0 * u
    x0 = cx - (L + gap + D) / 2.0
    tz = rg.PolylineCurve([rg.Point3d(x0, cy - D / 2, 0), rg.Point3d(x0 + L, cy - d / 2, 0), rg.Point3d(x0 + L, cy + d / 2, 0),
                           rg.Point3d(x0, cy + D / 2, 0), rg.Point3d(x0, cy - D / 2, 0)])
    ccx = x0 + L + gap + D / 2.0
    for c in (tz, rg.ArcCurve(rg.Circle(rg.Point3d(ccx, cy, 0), D / 2)), rg.ArcCurve(rg.Circle(rg.Point3d(ccx, cy, 0), d / 2))):
        _sheet_curve(c, li, job)

def _view_groups(job):
    """{view: [ids]} of everything drawn for one job (curves, fills, dimensions)."""
    g = {}
    for (j, v), ids in tagged().items():
        if j == job: g[v] = list(ids)
    return g

def _ids_box(ids, curves_only=False):
    bb = rg.BoundingBox.Empty
    for o in ids:
        ro = sc.doc.Objects.FindId(o)
        if ro is None: continue
        if curves_only and (not isinstance(ro.Geometry, rg.Curve) or kind_of(o) != "curve"): continue
        bb.Union(ro.Geometry.GetBoundingBox(True))
        if not curves_only and isinstance(ro.Geometry, rg.Dimension):
            # the bounding box of a dimension misses most of its (scaled) text: add the real text rectangle
            r = _text_rect(o, ro.Geometry)
            if r:
                bb.Union(rg.Point3d(r[0], r[1], 0)); bb.Union(rg.Point3d(r[2], r[3], 0))
    return bb

def _sheet(job, size, scale, info, lang, iso):
    _ensure_layers()
    s = _mm_scale()
    L = STYLE["sheet_labels"].get(lang) or STYLE["sheet_labels"]["en"]
    groups = _view_groups(job)
    if "front" not in groups: raise Exception("sheet: job %s has no front view" % job)
    isos = [v for v in groups if v.startswith("iso")]
    iso_v = (isos[0] if isos else None) if iso else None
    # old sheet of this job and its print frames go (the sheet replaces them)
    old = [o for o in (rs.AllObjects() or []) if rs.GetUserText(o, SHEET_TAG) == job]
    old += [o for o in (rs.ObjectsByLayer(layer_path("frames")) or []) if (rs.ObjectName(o) or "").startswith("%s%s_" % (FRAME_PREFIX, job))]
    if old: rs.DeleteObjects(old)
    lis = sc.doc.Layers.FindByFullPath(layer_path("sheet"), -1)
    lif = sc.doc.Layers.FindByFullPath(layer_path("sheet_frame"), -1)
    pw, ph = PAPER.get(size, PAPER["A3"])
    tb_w, tb_h = 180.0, 40.0
    clear = 4.0                     # free paper between the border and any text (top and sides; the title block has 6 mm)
    avail_w, avail_h = pw - 30.0 - 2 * clear, ph - 20.0 - tb_h - 6.0 - clear   # inside the border, above the title block
    text_mm = STYLE.get("sheet_text_mm", 3.5)

    def layout(f):
        """Target box (x0, y0) of each view group, relative to the front drawing's lower-left corner, and the
        layout's overall box. First angle: top view BELOW the front, right side view to the LEFT, left side view
        to the RIGHT, isometric (reference) to the right."""
        u = f * s                                      # one paper mm in model units
        gap = 12.0 * u
        title_room = 13.0 * u                          # view title + scale under each view (down to -11.5), clear of the dimensions
        cur = dict((v, (_ids_box(ids, True), _ids_box(ids))) for v, ids in groups.items() if v in ("front", "top", "right", "left", "back") or v == iso_v)
        fc, fe = cur["front"]
        pos = {"front": (0.0, 0.0)}                    # lower-left of the drawing (curves) box
        def ext(v, dx, dy):                            # extents box of view v once moved so its curves box is at (dx, dy)
            c, e = cur[v]
            return (e.Min.X - c.Min.X + dx, e.Min.Y - c.Min.Y + dy - title_room, e.Max.X - c.Min.X + dx, e.Max.Y - c.Min.Y + dy)
        boxes = {"front": ext("front", 0.0, 0.0)}
        if "top" in cur:
            c, e = cur["top"]
            dy = boxes["front"][1] - gap - (e.Max.Y - c.Min.Y)
            pos["top"] = (0.0, dy); boxes["top"] = ext("top", 0.0, dy)
        if "right" in cur:
            c, e = cur["right"]
            dx = boxes["front"][0] - gap - (e.Max.X - c.Min.X)
            pos["right"] = (dx, 0.0); boxes["right"] = ext("right", dx, 0.0)
        if "left" in cur:
            c, e = cur["left"]
            dx = boxes["front"][2] + gap - (e.Min.X - c.Min.X)
            pos["left"] = (dx, 0.0); boxes["left"] = ext("left", dx, 0.0)
        if iso_v:
            c, e = cur[iso_v]
            if "right" in boxes and "top" in boxes:
                # the free corner of a first-angle sheet: below the side view, beside the top view
                dx = boxes["top"][0] - gap - (e.Max.X - c.Min.X)
                dy = boxes["right"][1] - gap - (e.Max.Y - c.Min.Y)
            else:
                right_edge = max(b[2] for b in boxes.values())
                dx = right_edge + gap - (e.Min.X - c.Min.X)
                dy = boxes["front"][3] - (e.Max.Y - c.Min.Y)
            pos[iso_v] = (dx, dy); boxes[iso_v] = ext(iso_v, dx, dy)
        allb = (min(b[0] for b in boxes.values()), min(b[1] for b in boxes.values()),
                max(b[2] for b in boxes.values()), max(b[3] for b in boxes.values()))
        return pos, boxes, allb, cur

    def fits(f_):
        allb = layout(f_)[2]
        return (allb[2] - allb[0]) <= avail_w * f_ * s and (allb[3] - allb[1]) <= avail_h * f_ * s
    has_dims = any(kind_of(o) == "dim" for v, ids in groups.items() for o in ids)
    side_j = max(max(b[0].Max.X - b[0].Min.X, b[0].Max.Y - b[0].Min.Y) for b in layout(1.0)[3].values())
    def redim(f_):
        # dimension text sheet_text_mm high ON PAPER at scale f_ (rows grow with it, so fit is checked after)
        _dimensions(text_mm * f_ * s / side_j, STYLE["dim_offset_mult"], True, {}, False, {}, None, None, None,
                    only_jobs=[job])
        groups.clear(); groups.update(_view_groups(job))
    if scale:
        f = scale
        if has_dims: redim(f)
    else:
        # largest scale whose layout fits WITH its dimensions at their final paper size
        f = SCALES[-1]; miss = None
        for f_ in SCALES:
            if has_dims: redim(f_)
            if fits(f_):
                f = f_; break
            ab_ = layout(f_)[2]
            miss = "sheet %s: %s did not fit (needs %.0f x %.0f mm, room %.0f x %.0f)" % (
                job, _scale_label(f_), (ab_[2] - ab_[0]) / (f_ * s), (ab_[3] - ab_[1]) / (f_ * s), avail_w, avail_h)
        if miss: log(miss)
        if has_dims: log("sheet %s: dimensions at %.1f mm on paper" % (job, text_mm))
    pos, boxes, allb, cur = layout(f)
    u = f * s
    # dashed lines print at their paper length at this scale
    for v_, ids_ in groups.items():
        for o in ids_:
            if rs.GetUserText(o, AUX_TAG):
                ro = sc.doc.Objects.FindId(o); a = ro.Attributes.Duplicate()
                try:
                    a.LinetypePatternScale = f
                    sc.doc.Objects.ModifyAttributes(o, a, True)
                except Exception:
                    pass
    # where the sheet goes: below everything already in the file, left edge at the job's drawings
    doc_bb = rg.BoundingBox.Empty
    for ro in sc.doc.Objects:
        if ro.IsHidden: continue
        doc_bb.Union(ro.Geometry.GetBoundingBox(True))
    sx0 = min(b[0].Min.X for b in cur.values())
    sy1 = doc_bb.Min.Y - 40.0 * u
    sy0 = sy1 - ph * u
    sx1 = sx0 + pw * u
    bx0, by0, bx1, by1 = sx0 + 20.0 * u, sy0 + 10.0 * u, sx1 - 10.0 * u, sy1 - 10.0 * u
    # centre the layout in the area above the title block
    ax0, ay0, ax1, ay1 = bx0 + clear * u, by0 + tb_h * u + 6.0 * u, bx1 - clear * u, by1 - clear * u
    ox = (ax0 + ax1) / 2.0 - (allb[0] + allb[2]) / 2.0
    oy = (ay0 + ay1) / 2.0 - (allb[1] + allb[3]) / 2.0
    for v, (dx, dy) in pos.items():
        c = cur[v][0]
        mv = rg.Vector3d(ox + dx - c.Min.X, oy + dy - c.Min.Y, 0)
        rs.MoveObjects(groups[v], mv)
    # paper edge (thin), border (wide), title block
    _sheet_curve(_rect(sx0, sy0, sx1, sy1), lis, job)
    _sheet_curve(_rect(bx0, by0, bx1, by1), lif, job)
    tx1, ty0 = bx1, by0
    tx0, ty1 = tx1 - tb_w * u, ty0 + tb_h * u
    _sheet_curve(_rect(tx0, ty0, tx1, ty1), lif, job)
    rows = [ty0, ty0 + 13.0 * u, ty0 + 26.0 * u, ty1]
    for y in rows[1:3]:
        _sheet_curve(rg.LineCurve(rg.Point3d(tx0, y, 0), rg.Point3d(tx1, y, 0)), lis, job)
    hl, hv = 1.8 * u, 3.5 * u
    def cell(x0, x1, r, label, value, big=False):
        y0, y1 = rows[r], rows[r + 1]
        if x0 > tx0: _sheet_curve(rg.LineCurve(rg.Point3d(x0, y0, 0), rg.Point3d(x0, y1, 0)), lis, job)
        _sheet_text(label, rg.Point3d(x0 + 1.5 * u, y1 - 1.5 * u - hl, 0), hl, lis, job)
        if value:
            _sheet_text(value, rg.Point3d(x0 + 1.5 * u, y0 + 2.0 * u, 0), (5.0 * u if big else hv), lis, job)
    today = time.strftime("%Y-%m-%d")
    info = info or {}
    # top row: title / drawing number; middle: material / tolerance / units / scale; bottom: owner / author / date / sheet / symbol
    cell(tx0, tx0 + 120 * u, 2, L["title"], info.get("title", job), big=True)
    cell(tx0 + 120 * u, tx1, 2, L["number"], info.get("number", job))
    cell(tx0, tx0 + 70 * u, 1, L["material"], info.get("material", "-"))
    cell(tx0 + 70 * u, tx0 + 120 * u, 1, L["tolerance"], info.get("tolerance", STYLE.get("sheet_tolerance", "")))
    cell(tx0 + 120 * u, tx0 + 145 * u, 1, L["units"], "mm")
    cell(tx0 + 145 * u, tx1, 1, L["scale"], _scale_label(f))
    cell(tx0, tx0 + 60 * u, 0, L["owner"], info.get("owner", "-"))
    cell(tx0 + 60 * u, tx0 + 95 * u, 0, L["author"], info.get("author", "-"))
    cell(tx0 + 95 * u, tx0 + 125 * u, 0, L["date"], info.get("date", today))
    cell(tx0 + 125 * u, tx0 + 145 * u, 0, L["sheet"], info.get("sheet", "1/1"))
    cell(tx0 + 145 * u, tx1, 0, L["projection"], None)
    _projection_symbol(tx0 + 162.5 * u, ty0 + 5.0 * u, u, lis, job)
    # view titles: name + scale under each view (the isometric is a reference, not to scale)
    for v in pos:
        b = boxes[v]
        cx = ox + (b[0] + b[2]) / 2.0
        ext_min = oy + b[1] + 15.0 * u                 # lowest dimension or line of the view
        name = L["iso"] if v.startswith("iso") else L.get(v, v.upper())
        sub = L["ref"] if v.startswith("iso") else _scale_label(f)
        _sheet_text(name, rg.Point3d(cx, ext_min - 7.0 * u, 0), 3.5 * u, lis, job, "BottomCenter")
        _sheet_text(sub, rg.Point3d(cx, ext_min - 11.5 * u, 0), 2.5 * u, lis, job, "BottomCenter")
    sc.doc.Views.Redraw()
    log("sheet %s: %s %s, first angle, views %s, title block; print it at %s on %s paper"
        % (job, size, _scale_label(f), sorted(pos.keys()), _scale_label(f), size))
    fill = ((allb[2] - allb[0]) * (allb[3] - allb[1])) / (avail_w * avail_h * u * u)
    if fill < 0.3 and not scale:
        nxt = {"A4": "A3", "A3": "A2", "A2": "A1", "A1": "A0"}.get(size)
        log("sheet %s: the views use only %d%% of the sheet (the next scale did not fit)%s"
            % (job, int(fill * 100), (": offer size='%s'" % nxt) if nxt else ""))

# ---- dimensions on request: "the gap between these two legs", "seat height" ----
MANUAL_TAG = "td_manual"   # user text on dimensions added by add_dimension(): kept when the automatic ones are redone

def _resolve(x):
    """Object name, id or point -> ('obj', [ids]) or ('pt', Point3d)."""
    if isinstance(x, rg.Point3d): return "pt", x
    if isinstance(x, (tuple, list)) and len(x) == 3 and all(isinstance(c, (int, float)) for c in x):
        return "pt", rg.Point3d(x[0], x[1], x[2])
    if isinstance(x, System.Guid): return "obj", [x]
    s = str(x)
    try:
        g = System.Guid(s)
        if sc.doc.Objects.FindId(g) is not None: return "obj", [g]
    except Exception:
        pass
    ids = [o for o in (rs.ObjectsByName(s) or []) if is_source(o)]
    if not ids: raise Exception("add_dimension: nothing called '%s'" % s)
    return "obj", ids

def _world_bbox(ids):
    bb = rg.BoundingBox.Empty
    for o in ids: bb.Union(sc.doc.Objects.FindId(o).Geometry.GetBoundingBox(True))
    return bb

def _axis_links(job, ai, drs):
    """Which coordinates along world axis ai are already tied together by the job's automatic dimensions (every
    view): a union-find over the values their extension lines start from. Returns same(v1, v2) -> bool."""
    s = _mm_scale(); q = 0.05 * s
    parent = {}
    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def key(v): return int(round(v / q))
    unit = [rg.Vector3d.XAxis, rg.Vector3d.YAxis, rg.Vector3d.ZAxis][ai]
    for (j, v), ids in drs.items():
        if j != job or v.startswith("iso"): continue
        right, up, zax, d = frame(v)
        if abs(right * unit) > 0.999: hz = True
        elif abs(up * unit) > 0.999: hz = False
        else: continue
        crv = [o for o in ids if kind_of(o) == "curve"]
        xv = _view_xform(j, v, crv)
        if xv is None: continue
        T = xv[0]
        def to2d(val):
            p = rg.Point3d(val if ai == 0 else 0, val if ai == 1 else 0, val if ai == 2 else 0); p.Transform(T)
            return p.X if hz else p.Y
        u0 = to2d(0.0); k_ = to2d(1.0) - u0
        if abs(k_) < 1e-12: continue
        for o in ids:
            if kind_of(o) != "dim" or rs.GetUserText(o, MANUAL_TAG): continue
            g = sc.doc.Objects.FindId(o).Geometry
            if isinstance(g, rg.LinearDimension):
                if (abs(g.Plane.XAxis.X) > 0.5) != hz: continue
                # the arrow tips share the measured coordinate with the points the extension lines start from
                pts = [g.Plane.PointAt(g.Arrowhead1End.X, g.Arrowhead1End.Y), g.Plane.PointAt(g.Arrowhead2End.X, g.Arrowhead2End.Y)]
            elif isinstance(g, rg.OrdinateDimension):
                dp = g.Plane.PointAt(g.DefPoint.X, g.DefPoint.Y); org = g.Plane.Origin
                val = rs.DimensionValue(o) or 0.0
                if abs(abs((dp.X - org.X) if hz else (dp.Y - org.Y)) - val) > q: continue
                pts = [org, dp]
            else:
                continue
            ks = [key(((p.X if hz else p.Y) - u0) / k_) for p in pts]
            parent[find(ks[0])] = find(ks[1])
    return lambda v1, v2: find(key(v1)) == find(key(v2))

def _add_dimension(a, b, axis, ref, view, job, side, text):
    _ensure_layers()
    ka, va = _resolve(a); kb, vb = _resolve(b)
    ba = _world_bbox(va) if ka == "obj" else rg.BoundingBox(va, va)
    bbx = _world_bbox(vb) if kb == "obj" else rg.BoundingBox(vb, vb)
    ca, cb = ba.Center, bbx.Center
    if axis is None:
        d = cb - ca
        axis = "xyz"[[abs(d.X), abs(d.Y), abs(d.Z)].index(max(abs(d.X), abs(d.Y), abs(d.Z)))]
    ai = "xyz".index(axis)
    lo_a, hi_a = ba.Min[ai], ba.Max[ai]
    lo_b, hi_b = bbx.Min[ai], bbx.Max[ai]
    first_low = (ca[ai] <= cb[ai])
    if ref == "center": va_, vb_ = ca[ai], cb[ai]
    elif ref == "far": va_, vb_ = (lo_a, hi_b) if first_low else (hi_a, lo_b)
    else: va_, vb_ = (hi_a, lo_b) if first_low else (lo_a, hi_b)      # "near": clear gap between facing sides
    if job is None:
        for ids in (va if ka == "obj" else [], vb if kb == "obj" else []):
            for o in ids:
                job = job or rs.GetUserText(o, JOB_TAG)
    drs = tagged()
    if job is None:
        jobs = sorted(set(k[0] for k in drs.keys()))
        if len(jobs) != 1: raise Exception("add_dimension: say which job (job=...): %s" % jobs)
        job = jobs[0]
    pref = STYLE.get("dim_view_pref") or []
    cand = [view] if view else [v for v in pref if (job, v) in drs] + sorted(v for (j, v) in drs.keys() if j == job and v not in pref and not v.startswith("iso"))
    unit = [rg.Vector3d.XAxis, rg.Vector3d.YAxis, rg.Vector3d.ZAxis][ai]
    for vname in cand:
        if (job, vname) not in drs: continue
        right, up, zax, d = frame(vname)
        if abs(right * unit) > 0.999: horiz = True
        elif abs(up * unit) > 0.999: horiz = False
        else: continue
        crv = [o for o in drs[(job, vname)] if kind_of(o) == "curve"]
        xv = _view_xform(job, vname, crv)
        if xv is None: continue
        T = xv[0]
        box = bbox(crv); x0, y0, x1, y1 = box
        def proj_box(bb):
            pts = []
            for p in bb.GetCorners():
                q = rg.Point3d(p); q.Transform(T); pts.append(q)
            return min(p.X for p in pts), min(p.Y for p in pts), max(p.X for p in pts), max(p.Y for p in pts)
        pa_box, pb_box = proj_box(ba), proj_box(bbx)
        def to2d(val):
            q = rg.Point3d(val if ai == 0 else 0, val if ai == 1 else 0, val if ai == 2 else 0); q.Transform(T)
            return q.X if horiz else q.Y
        ua, ub = to2d(va_), to2d(vb_)
        sd_ = side or ("below" if horiz else "left")
        far_side = sd_ in ("above", "right")
        # extension lines start on the objects' side facing the dimension
        if horiz:
            ya = pa_box[3] if far_side else pa_box[1]; yb = pb_box[3] if far_side else pb_box[1]
            p1, p2 = rg.Point3d(ua, ya, 0), rg.Point3d(ub, yb, 0)
        else:
            xa = pa_box[2] if far_side else pa_box[0]; xb = pb_box[2] if far_side else pb_box[0]
            p1, p2 = rg.Point3d(xa, ua, 0), rg.Point3d(xb, ub, 0)
        # text size and style of this job, line outside every dimension already on that side
        boxes_j = [bbox([o for o in drs[k] if kind_of(o) == "curve"]) for k in drs.keys() if k[0] == job and not k[1].startswith("iso")]
        side_j = max(max(bx[2] - bx[0], bx[3] - bx[1]) for bx in boxes_j if bx)
        th = side_j * _ds("dim_text_frac")
        dec = _job_decimals(side_j)
        dst = sc.doc.DimStyles.FindName(_dim_style(th, dec))
        # same look as the job's automatic dimensions when there are any (a sheet may have resized their text)
        auto = [o for k_ in drs.keys() if k_[0] == job for o in drs[k_]
                if kind_of(o) == "dim" and not rs.GetUserText(o, MANUAL_TAG)]
        for o_ in auto:
            st_ = sc.doc.DimStyles.FindId(sc.doc.Objects.FindId(o_).Geometry.DimensionStyleId)
            if st_ is not None and not st_.Name.endswith("tight"):
                dst = st_; th = st_.TextHeight * (st_.DimensionScale or 1.0); break
        rowgap = th * 2.6
        dims = [o for o in drs[(job, vname)] if kind_of(o) == "dim"]
        db = bbox(dims) if dims else None
        if horiz:
            off = (max(y1, db[3] if db else y1) + rowgap) if far_side else (min(y0, db[1] if db else y0) - rowgap)
            if not db: off = (y1 + th * STYLE["dim_offset_mult"]) if far_side else (y0 - th * STYLE["dim_offset_mult"])
        else:
            off = (max(x1, db[2] if db else x1) + rowgap) if far_side else (min(x0, db[0] if db else x0) - rowgap)
            if not db: off = (x1 + th * STYLE["dim_offset_mult"]) if far_side else (x0 - th * STYLE["dim_offset_mult"])
        li = sc.doc.Layers.FindByFullPath(layer_path("dims"), -1)
        # the request itself is stored on the dimension, so dimensions(redo=True) can place it again outside the
        # rebuilt automatic rows instead of leaving it where they now land
        def plain(x):
            if isinstance(x, rg.Point3d): return (x.X, x.Y, x.Z)
            if isinstance(x, (tuple, list)): return tuple(float(c) for c in x)
            return str(x)
        spec = repr((plain(a), plain(b), axis, ref, view, job, side, text))
        def attr():
            at = _dim_attr(li, "%s|%s" % (job, vname)); at.SetUserString(MANUAL_TAG, spec); return at
        first_new = len(_NEW_DIMS)
        if abs(ub - ua) < 1e-9: raise Exception("add_dimension: the two references are at the same %s" % axis)
        _chain([p1, p2] if ua < ub else [p2, p1], horiz, off, dst, attr, th, dec=dec)
        redundant = False
        if not text:
            # ISO 129-1: a size that already follows from other dimensions is auxiliary, in parentheses
            try: redundant = _axis_links(job, ai, drs)(va_, vb_)
            except Exception: redundant = False
        if text: rs.DimensionUserText(_NEW_DIMS[-1], text)
        elif redundant: rs.DimensionUserText(_NEW_DIMS[-1], u"(<>)")
        _declutter(_NEW_DIMS[first_new:], crv, th, fixed=dims)
        log("add_dimension: %s|%s %s=%.4g (%s, %s)%s" % (job, vname, axis, abs(vb_ - va_), ref, sd_,
            " -- already follows from the automatic dimensions: shown as auxiliary (...)" if redundant else ""))
        sc.doc.Views.Redraw()
        return
    raise Exception("add_dimension: no drawing of job %s shows the %s axis" % (job, axis))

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
    n = {"curve": 0, "hatch": 0, "dim": 0, "frame": 0, "aux": 0, "other": 0}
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

def dimensions(text_frac=None, off_mult=None, redo=False, override=None, chain=False, diam=None,
               features=None, positions=None, once=None, mode=None):
    """features=True (default): diameters 'n x D', radii 'n x R' and hole positions read from the 3D model,
    each overall size only once (once=True). positions: 'baseline' (default) or 'chain'.
    features=False: old behaviour, overall size per view (+ chain=True partials from the 2D lines).
    mode: 'presentation' (gray, bars) or 'technical' (black, arrows, comma); None = STYLE dim_mode.
    override: {(job, view, 'w' or 'h'): 'text'} replaces an overall dimension text.
    diam: {(job, view, 'w' or 'h'): True} prefixes an overall dimension with a diameter sign."""
    if mode: set_dim_mode(mode)
    _run(_dimensions, text_frac, off_mult or STYLE["dim_offset_mult"], redo, override, chain, diam,
         features, positions, once)

def add_dimension(a, b, axis=None, ref="near", view=None, job=None, side=None, text=None, mode=None):
    """One dimension on request between a and b: object names (e.g. 'Leg 1'), object ids or 3D points (x, y, z).
    ref: 'near' = clear gap between the facing sides (default), 'center' = centre to centre, 'far' = outside to outside.
    axis: 'x', 'y' or 'z' (default: the direction from a to b). view: default = first of STYLE dim_view_pref that shows
    that axis. side: 'below'/'above' for widths, 'left'/'right' for heights (default below/left), always outside
    the dimensions already there. text: replaces the value ('<>' = measured value). Kept by dimensions(redo=True)."""
    if mode: set_dim_mode(mode)
    _run(_add_dimension, a, b, axis, ref, view, job, side, text)

def hidden_lines(job=None, views=None, redo=False):
    """Hidden edges as thin dashed lines (ISO 128-2, 02.1) on 'Hidden Lines', for the given views (default: every
    orthographic view; e.g. views=["front"]). ISO: show them only where they clarify (a hole, a pocket, a rebate);
    in furniture they usually clutter. Holes seen from the side then also get their axis when dimensions are redone."""
    _run(_hidden_lines, job, list(views) if views else None, redo, None)

def sheet(job="A", size=None, scale=None, info=None, lang="en", iso=True):
    """A drawing sheet for one job: ISO paper (A4..A0, default STYLE sheet_size) drawn in model space at a standard
    scale (chosen to fit unless scale= model mm per paper mm, e.g. 10 for 1:10), views moved into a first-angle
    layout (top below the front, right side view on its left, left side view on its right, isometric as a reference),
    ISO 7200 title block with the first-angle symbol, a title and scale under each view. Dimension texts are redone
    at STYLE sheet_text_mm on paper when far from it. Replaces the job's print frames.
    info: {"title", "number", "material", "tolerance", "owner", "author", "date", "sheet"}; lang: "en" or "es"."""
    _run(_sheet, job, size or STYLE.get("sheet_size", "A3"), scale, info, lang, iso)

def print_frames(margin_frac=None, gap_frac=None, round_to=None, redo=False):
    """Equal-size white frames centered on every drawing, laid out as a grid (rows = jobs, columns = views)."""
    _run(_print_frames, margin_frac or STYLE["frame_margin_frac"], gap_frac or STYLE["frame_gap_frac"], round_to, redo)

def run_all(views, job_name="A", job_gap=None, with_fills=True, with_dimensions=True, with_frames=True,
            override=None, chain=False, diam=None, features=None, positions=None, once=None, mode=None):
    """Full pipeline: layers, make2d, lines, fills, dimensions (non-isometric only) and print frames.
    Fills use the face tones stored by analyze(); faces never analyzed are classified on the fly.
    Dimension options as in dimensions()."""
    if mode: set_dim_mode(mode)
    _start()
    new_jobs = {}                      # lines/fills only touch the jobs made by THIS run, not every drawing in the file
    steps = [("make2d", lambda: new_jobs.update(j=_make2d(list(views), job_name, job_gap, 0.25))),
             ("lines", lambda: _lines(None, jobs=new_jobs.get("j")))]
    if with_fills: steps.append(("fills", lambda: _fills(False, None, jobs=new_jobs.get("j"))))
    if with_dimensions: steps.append(("dimensions", lambda: _dimensions(_ds("dim_text_frac"), STYLE["dim_offset_mult"], False, override, chain, diam,
                                                                         features, positions, once)))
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

def clean(job=None, what=("curve", "hatch", "dim", "aux"), frames=False, unmark=True):
    """Delete ONLY what the skill created (tagged objects). Ask the user before calling it."""
    _run(_clean, job, what, frames, unmark)
