"""Build the cars in Blender (bpy) from real-car references and export them as GLB.
Usage: python3 tools/blender_cars.py <out_dir> [wrangler jimny jspace altis kuga]

References (downloaded 2026-12-22):
  Wrangler TJ  getoutlines.com free blueprints jeep-01.gif / chrysler-jeep-05.gif + Roy's photo (light blue, black hardtop)
  Jimny JB43   getoutlines.com suzuki-jimny-2012.png + Roy's photo (gunmetal, rack, snorkel, steel bumper)
  J Space      Wikimedia Commons "CMC J Space 001-010" + Roy's photos (white, black hex grille, black bull bar)
  Altis E210   getoutlines.com Toyota-Corolla-12-Gen-E210-Sedan-Sporty-2019 preview
  Kuga CX482   Wikimedia Commons 2020 Ford Kuga Titanium / ST-Line photos (pre-facelift face, as Roy chose)

Axes: Blender X = width (+X is the car's right), Z = up, front toward +Y (the glTF exporter makes that glTF -Z,
which the site treats as the front). Metres, origin on the ground under the middle of the car.
Profiles are written in d = metres back from the front bumper tip, so numbers read straight off a side view.

The site (fieldFinish in index.html) hides meshes whose material is "tire" and draws a spinning wheel in each one's
bounding box, so every road wheel is its own object with material "tire". A tire whose thickness runs along the length
(a rear-mounted spare) is drawn as a fixed spare. Paint materials are named paint_* so the site gives them a car-paint
finish but keeps their colour. Plain colours only, no textures, so the files stay small for phones."""
import bpy, bmesh, math, sys, os
from mathutils import Vector, Matrix

OUT = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else sys.argv[1]
ARGS = sys.argv[sys.argv.index("--") + 2:] if "--" in sys.argv else sys.argv[2:]
WANT = ARGS or ["wrangler", "jimny", "jspace", "altis", "kuga"]

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _mats.clear()

# ------------------------------------------------------------------ materials
_mats = {}
def mat(name, hexrgb, rough=.6, metal=0.0):
    if name in _mats: return _mats[name]
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    c = [int(hexrgb[i:i+2], 16)/255 for i in (1, 3, 5)]
    lin = [x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4 for x in c]
    b.inputs["Base Color"].default_value = (*lin, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    m.diffuse_color = (*lin, 1)
    _mats[name] = m
    return m

def M(key):
    return _mats[key]

def base_mats(paint, lens="#B7C6CC"):
    mat("paint_body", paint, .35, .4)
    mat("glass", "#1E363C", .08, .3)
    mat("trim_black", "#1B1D1E", .7)
    mat("plastic_dark", "#2A2C2D", .8)
    mat("chrome", "#C9CCCE", .2, .9)
    mat("headlight", lens, .15, .3)
    mat("lamp_red", "#A31112", .3)
    mat("amber", "#E46A10", .3)
    mat("seam", "#151813", .8)
    mat("wheel_well", "#101112", .95)
    mat("tire", "#181919", .9)
    mat("plate", "#F2F2EC", .5)

def assign(o, m):
    o.data.materials.clear(); o.data.materials.append(m)

def link(name, bm):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(o)
    return o

def apply_mods(o):
    bpy.context.view_layer.objects.active = o
    for md in list(o.modifiers):
        bpy.ops.object.modifier_apply(modifier=md.name)

def smooth(o, angle=38):
    for p in o.data.polygons: p.use_smooth = True
    md = o.modifiers.new("es", "EDGE_SPLIT"); md.split_angle = math.radians(angle)
    apply_mods(o)

# ------------------------------------------------------------------ helpers in car coordinates
class Car:
    def __init__(self, L):
        self.L = L
    def Y(self, d):            # d metres back from the front tip -> Blender Y
        return self.L/2 - d
    def P(self, x, d, z):
        return Vector((x, self.Y(d), z))

def interp(keys, d):
    """piecewise-linear lookup in [(d, value), ...]"""
    if d <= keys[0][0]: return keys[0][1]
    for (d0, v0), (d1, v1) in zip(keys, keys[1:]):
        if d <= d1:
            t = 0 if d1 == d0 else (d - d0)/(d1 - d0)
            return v0 + (v1 - v0)*t
    return keys[-1][1]

def section(p):
    """right half of the body cross-section, bottom centre -> top centre (13 points)"""
    zb, zs, zt, hw, gw, sh = p["zb"], p["zs"], p["zt"], p["hw"], p["gw"], p["sh"]
    rb, rt, cr = p["rb"], p["rt"], p["crown"]
    gh = max(0.0, zt - zs)
    r = min(rt, gh*.4) if gh > .02 else 0.0
    zw = zs + .012
    pts = [(0, zb), (hw - rb, zb), (hw - rb*.3, zb + rb*.3), (hw, zb + rb),
           (hw, (zb + rb + zs - .04)/2), (hw, zs - .04), (hw - .012, zs),
           (hw - sh, zw),
           ((hw - sh + gw)/2 + p.get("bulge", 0), zw + max(0, zt - max(r, p.get("wt", 0) if gh > .02 else 0) - zw)*.5),
           (gw, max(zw, zt - max(r, p.get("wt", 0) if gh > .02 else 0))),
           (gw - r*.6 - (0 if gh > .02 else (gw - hw*.5)*0), max(zw, zt - r*.15)),
           (gw*.5, max(zw, zt) + cr*.75),
           (0, max(zw, zt) + cr)]
    return pts

def loft(car, name, keys, d0, d1, step, matfn, extra_d=()):
    """Body from cross-sections. keys: {param: [(d, value), ...]}. matfn(d, row) -> material name, row 0..11 (bottom..top)"""
    ds = []; d = d0
    while d < d1 - 1e-6:
        ds.append(d); d += step
    ds.append(d1)
    ds = sorted(set([round(x, 4) for x in ds] + [x for x in extra_d if d0 < x < d1]))
    bm = bmesh.new()
    rings = []
    for d in ds:
        p = {k: interp(v, d) for k, v in keys.items()}
        half = section(p)
        full = half + [(-x, z) for (x, z) in reversed(half[1:-1])]
        rings.append([bm.verts.new((x, car.Y(d), z)) for (x, z) in full])
    n = len(rings[0]); nh = 12
    mats = {}
    def mi(mname):
        if mname not in mats: mats[mname] = len(mats)
        return mats[mname]
    for i in range(len(rings) - 1):
        dm = (ds[i] + ds[i+1])/2
        for j in range(n):
            k = (j + 1) % n
            f = bm.faces.new((rings[i][j], rings[i][k], rings[i+1][k], rings[i+1][j]))
            row = j if j < nh else (n - 1 - j)    # mirror rows of the left half
            f.material_index = mi(matfn(dm, row, 1 if j < nh else -1))
    fa = bm.faces.new(rings[0]); fa.material_index = mi(matfn(-1, -1, 0))
    fb = bm.faces.new(rings[-1][::-1]); fb.material_index = mi(matfn(99, -1, 0))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.triangulate(bm, faces=[fa, fb])
    o = link(name, bm)
    for mname in sorted(mats, key=mats.get): o.data.materials.append(M(mname))
    return o

def boolean(o, cutter, op="DIFFERENCE"):
    md = o.modifiers.new("b", "BOOLEAN"); md.object = cutter; md.operation = op; md.solver = "EXACT"
    md.material_mode = "TRANSFER"
    apply_mods(o)
    bpy.data.objects.remove(cutter, do_unlink=True)

def cyl_obj(name, r, depth, loc, m, axis="X", verts=24):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=depth, location=loc)
    o = bpy.context.object; o.name = name
    if axis == "X": o.rotation_euler = (0, math.pi/2, 0)
    elif axis == "Y": o.rotation_euler = (math.pi/2, 0, 0)
    bpy.ops.object.transform_apply(rotation=True)
    assign(o, m); return o

def box(name, c, size, m, bev=0.0, seg=2, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=c)
    o = bpy.context.object; o.name = name; o.scale = size; o.rotation_euler = rot
    bpy.ops.object.transform_apply(scale=True, rotation=True)
    if bev:
        md = o.modifiers.new("bev", "BEVEL"); md.width = bev; md.segments = seg; md.limit_method = "ANGLE"
        apply_mods(o)
    assign(o, m); return o

def arch_cut(car, body, d_axle, r, x_out, depth, z_c):
    for s in (-1, 1):
        c = cyl_obj("cut", r, depth + .3, (s*(x_out - depth/2 + .15), car.Y(d_axle), z_c), M("wheel_well"), verts=40)
        boolean(body, c)

def flare(car, name, d_axle, z_c, r_in, r_out, x_in, x_out, a0, a1, m, segs=18, side=(-1, 1)):
    """arched fender flare: ring sector around the axle, a0/a1 in degrees (0 = toward the front, 90 = up)"""
    objs = []
    for s in side:
        bm = bmesh.new(); prev = None; first = None
        for i in range(segs + 1):
            a = math.radians(a0 + (a1 - a0)*i/segs)
            ca, sa = math.cos(a), math.sin(a)
            ring = [bm.verts.new((s*x, car.Y(d_axle) + rr*ca, z_c + rr*sa)) for (x, rr) in
                    ((x_in, r_in), (x_out, r_in), (x_out, r_out), (x_in, r_out))]
            if prev:
                for j in range(4):
                    bm.faces.new((prev[j], prev[(j+1) % 4], ring[(j+1) % 4], ring[j]))
            else: first = ring
            prev = ring
        bm.faces.new(first); bm.faces.new(prev[::-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        o = link(name, bm); assign(o, m); objs.append(o)
    return objs

def prism_x(name, pts, x0, x1, m):
    """extrude a side-view outline [(d, z) in car Y metres] across X from x0 to x1"""
    bm = bmesh.new()
    a = [bm.verts.new((x0, y, z)) for y, z in pts]
    b = [bm.verts.new((x1, y, z)) for y, z in pts]
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(a[::-1]); bm.faces.new(b)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = link(name, bm); assign(o, m); return o

def tires(car, axles, R, W, track):
    for k, d in enumerate(axles):
        for s in (-1, 1):
            o = cyl_obj(f"tire_{k}{'L' if s < 0 else 'R'}", R, W, (s*track/2, car.Y(d), R), M("tire"), verts=28)

def tube(name, pts, r, m, verts=8):
    """bent tube through points (Blender coords)"""
    curve = bpy.data.curves.new(name, "CURVE"); curve.dimensions = "3D"
    sp = curve.splines.new("POLY"); sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts): sp.points[i].co = (*p, 1)
    curve.bevel_depth = r; curve.bevel_resolution = 1; curve.use_fill_caps = True
    o = bpy.data.objects.new(name, curve); bpy.context.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o; o.select_set(True)
    bpy.ops.object.convert(target="MESH"); o.select_set(False)
    assign(o, m); return o

def mirror_x(o):
    """add a copy mirrored across X"""
    c = o.copy(); c.data = o.data.copy(); bpy.context.collection.objects.link(c)
    c.scale.x = -1
    bpy.context.view_layer.objects.active = c
    bpy.ops.object.select_all(action="DESELECT"); c.select_set(True)
    bpy.ops.object.transform_apply(scale=True)
    me = c.data; me.flip_normals()
    return c

def both(fn):
    """call fn(s) for s in -1, +1 and return the objects"""
    return [fn(s) for s in (-1, 1)]


# ------------------------------------------------------------------ decals: flat outlines projected onto the body
from mathutils.bvhtree import BVHTree
def bvh(*objs):
    bm = bmesh.new()
    for o in objs:
        t = bmesh.new(); t.from_mesh(o.data); t.transform(o.matrix_world)
        me = bpy.data.meshes.new("tmp"); t.to_mesh(me); t.free(); bm.from_mesh(me); bpy.data.meshes.remove(me)
    tree = BVHTree.FromBMesh(bm); bm.free(); return tree

def _inside(pt, poly):
    x, y = pt; c = False; n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]; x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0)*(x1 - x0)/(y1 - y0): c = not c
    return c

def rect(u0, v0, u1, v1, r=0.0, n=4):
    """rounded rectangle outline"""
    if r <= 0: return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    pts = []
    for cx, cy, a0 in ((u1 - r, v0 + r, -90), (u1 - r, v1 - r, 0), (u0 + r, v1 - r, 90), (u0 + r, v0 + r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90*i/n); pts.append((cx + r*math.cos(a), cy + r*math.sin(a)))
    return pts

def ellipse(cu, cv, ru, rv, n=20):
    return [(cu + ru*math.cos(2*math.pi*i/n), cv + rv*math.sin(2*math.pi*i/n)) for i in range(n)]

def rounded(poly, r, n=3):
    """round every corner of a polygon by about r"""
    out = []; m = len(poly)
    for i in range(m):
        p0, p1, p2 = Vector(poly[i - 1]), Vector(poly[i]), Vector(poly[(i + 1) % m])
        a, b = (p0 - p1), (p2 - p1)
        ra = min(r, a.length*.45); rb = min(r, b.length*.45)
        s, e = p1 + a.normalized()*ra, p1 + b.normalized()*rb
        for k in range(n + 1):
            t = k/n; q = (1 - t)**2*s + 2*(1 - t)*t*p1 + t*t*e; out.append((q.x, q.y))
    return out

def decal(car, tree, name, poly, plane, m, proud=.004, step=.04):
    """project a 2D outline onto the body. plane: 'front'/'rear' (u=x, v=z), 'R'/'L' (u=d, v=z), 'top' (u=x, v=d)"""
    from scipy.spatial import Delaunay
    def ray(u, v):
        if plane == "front": return Vector((u, 20, v)), Vector((0, -1, 0))
        if plane == "rear": return Vector((u, -20, v)), Vector((0, 1, 0))
        if plane == "R": return Vector((20, car.Y(u), v)), Vector((-1, 0, 0))
        if plane == "L": return Vector((-20, car.Y(u), v)), Vector((1, 0, 0))
        return Vector((u, car.Y(v), 20)), Vector((0, 0, -1))
    pts = []
    for i in range(len(poly)):
        a, b = Vector(poly[i]), Vector(poly[(i + 1) % len(poly)])
        k = max(1, int((b - a).length/(step*.5)))
        pts += [tuple(a.lerp(b, j/k)) for j in range(k)]
    us = [p[0] for p in poly]; vs = [p[1] for p in poly]
    u = min(us) + step*.5
    while u < max(us):
        v = min(vs) + step*.5
        while v < max(vs):
            if _inside((u, v), poly):
                dmin = min((Vector((u, v)) - Vector(q)).length for q in pts[::3])
                if dmin > step*.35: pts.append((u, v))
            v += step
        u += step
    tri = Delaunay(pts)
    bm = bmesh.new(); vmap = {}
    def vert(i):
        if i in vmap: return vmap[i]
        o, d = ray(*pts[i]); hit = tree.ray_cast(o, d)
        if hit[0] is None: vmap[i] = None; return None
        n = hit[1] if hit[1].dot(d) < 0 else -hit[1]
        vmap[i] = (bm.verts.new(hit[0] + n*proud), n); return vmap[i]
    for t in tri.simplices:
        c = sum((Vector(pts[i]) for i in t), Vector((0, 0)))/3
        if not _inside(tuple(c), poly): continue
        vv = [vert(i) for i in t]
        if any(x is None for x in vv): continue
        try:
            f = bm.faces.new([x[0] for x in vv])
        except ValueError: continue
        f.normal_update()
        if f.normal.dot(vv[0][1]) < 0: f.normal_flip()
    o = link(name, bm); assign(o, m)
    for p in o.data.polygons: p.use_smooth = True
    return o

def strip(car, tree, name, pts, w, plane, m, proud=.003):
    """thin line (door seams, trim) along a polyline in plane coords"""
    out = []
    for a, b in zip(pts, pts[1:]):
        a, b = Vector(a), Vector(b); t = (b - a).normalized(); nrm = Vector((-t.y, t.x))*w/2
        out.append(decal(car, tree, name, [tuple(a - nrm), tuple(b - nrm), tuple(b + nrm), tuple(a + nrm)], plane, m, proud,
                         step=max(w*2, .03)))
    return out

def window(car, tree, poly, side_planes=("L", "R"), frame=.018, mat_frame="trim_black", rr=.04):
    """side glass with a black rubber surround, on both sides"""
    for pl in side_planes:
        decal(car, tree, "winframe", rounded(_grow(poly, frame), rr + frame), pl, M(mat_frame), .003)
        decal(car, tree, "glass", rounded(poly, rr), pl, M("glass"), .006)

def _grow(poly, g):
    """offset a convex-ish polygon outward by g (centroid scaling per vertex)"""
    c = sum((Vector(p) for p in poly), Vector((0, 0)))/len(poly)
    out = []
    for p in poly:
        v = Vector(p) - c
        out.append(tuple(c + v*(1 + g/max(v.length, 1e-6))))
    return out

# ------------------------------------------------------------------ export
def join_by_material():
    """one mesh per material (except road wheels, which must stay separate for the site)"""
    groups = {}
    for o in list(bpy.context.scene.objects):
        if o.type != "MESH": continue
        if len(o.data.materials) > 1:
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.select_all(action="DESELECT"); o.select_set(True)
            bpy.ops.mesh.separate(type="MATERIAL")
    for o in list(bpy.context.scene.objects):
        if o.type != "MESH" or not o.data.materials: continue
        n = o.data.materials[0].name
        if n == "tire": continue
        groups.setdefault(n, []).append(o)
    for mname, objs in groups.items():
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs: o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        if len(objs) > 1: bpy.ops.object.join()
        objs[0].name = mname
    # drop unused material slots
    for o in bpy.context.scene.objects:
        if o.type == "MESH" and len(o.data.materials) > 1:
            used = {p.material_index for p in o.data.polygons}
            keep = o.data.materials[min(used)] if used else o.data.materials[0]
            o.data.materials.clear(); o.data.materials.append(keep)
            for p in o.data.polygons: p.material_index = 0

def export(name):
    join_by_material()
    path = os.path.join(OUT, name)
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=False,
                              export_apply=True, export_yup=True, export_materials="EXPORT")
    tris = sum(len(o.data.polygons) for o in bpy.context.scene.objects if o.type == "MESH")
    print("wrote", path, os.path.getsize(path), "faces", tris)


# ================================================================== Jeep Wrangler TJ hardtop (Roy's: light blue, black hardtop)
def build_wrangler():
    reset(); base_mats("#A8D6E6")
    mat("hardtop_black", "#1C201F", .55, .1)
    L = 3.88; car = Car(L)
    R, TW, TRACK = .372, .235, 1.475
    AF, AR = .67, .67 + 2.372
    BODY_END = 3.52
    ks = {  # tub + hood in one loft; the hood is narrower than the tub, the hardtop sits on the tub
        "zb":   [(.12, .52), (.4, .47), (1.3, .43), (3.3, .44), (BODY_END, .47)],
        "zs":   [(.12, 1.03), (.16, 1.06), (.5, 1.09), (1.38, 1.13), (1.42, 1.11), (2.0, 1.11), (BODY_END, 1.11)],
        "zt":   [(.12, 1.03), (.16, 1.06), (.5, 1.09), (1.38, 1.13), (1.42, 1.17), (1.47, 1.22), (1.80, 1.74),
                 (1.83, 1.765), (3.44, 1.765), (BODY_END, 1.74)],
        "hw":   [(.12, .50), (.17, .52), (1.39, .53), (1.41, .715), (BODY_END, .715)],
        "gw":   [(.12, .44), (1.39, .47), (1.41, .62), (1.47, .63), (1.80, .645), (1.83, .66), (BODY_END, .66)],
        "sh":   [(.12, .03), (1.39, .03), (1.41, .035), (BODY_END, .035)],
        "rb":   [(.12, .03), (BODY_END, .03)],
        "rt":   [(.12, .02), (1.40, .02), (1.83, .05), (BODY_END, .05)],
        "crown": [(.12, .0), (.4, .02), (1.38, .02), (1.42, .0), (1.83, .015), (BODY_END, .01)],
    }
    def mf(d, row, side):
        if row >= 7 and d > 1.83: return "hardtop_black"
        return "paint_body"
    body = loft(car, "body", ks, .12, BODY_END, .04, mf, extra_d=(1.38, 1.40, 1.41, 1.42, 1.47, 1.80, 1.83, 3.44))
    arch_cut(car, body, AR, .45, .72, .30, R + .02)
    smooth(body)
    fenders = []
    for s in (-1, 1):   # flat-topped front wings over the wheels, like the real TJ
        pts = [(car.Y(.16), .62), (car.Y(.18), .97), (car.Y(.5), 1.00), (car.Y(1.40), 1.04), (car.Y(1.40), .52), (car.Y(1.15), .45)]
        f = prism_x("fender", pts, s*.50, s*.80, M("paint_body"))
        arch_cut(car, f, AF, .46, .80, .33, R + .02); smooth(f); fenders.append(f)
    T = bvh(body, *fenders)
    flare(car, "flare", AF, R + .02, .44, .53, .70, .85, 5, 178, M("trim_black"))
    flare(car, "flare", AR, R + .02, .44, .53, .64, .85, 2, 178, M("trim_black"))
    # glass: windshield in its body-colour frame, hardtop door and quarter windows, tailgate glass
    decal(car, T, "wsrubber", rect(-.615, 1.205, .615, 1.735, .03), "front", M("trim_black"), .003)
    decal(car, T, "glass", rect(-.59, 1.225, .59, 1.715, .03), "front", M("glass"), .006)
    window(car, T, [(1.88, 1.17), (2.50, 1.17), (2.50, 1.62), (1.92, 1.62)])
    window(car, T, [(2.62, 1.17), (3.38, 1.17), (3.38, 1.60), (2.62, 1.60)], rr=.07)
    decal(car, T, "glass", rect(-.55, 1.19, .55, 1.66, .06), "rear", M("glass"), .006)
    # grille: seven slots, round headlamps with chrome rings, amber parking and turn lamps
    for i in range(7):
        decal(car, T, "slot", rect((i - 3)*.075 - .021, .66, (i - 3)*.075 + .021, .97, .015), "front", M("trim_black"), .004)
    for s in (-1, 1):
        decal(car, T, "ring", ellipse(s*.36, .86, .10, .10, 24), "front", M("chrome"), .006)
        decal(car, T, "lamp", ellipse(s*.36, .86, .082, .082, 24), "front", M("headlight"), .012)
        decal(car, T, "park", rect(s*.38 - .06, .68, s*.38 + .06, .73, .01), "front", M("amber"), .006)
        decal(car, T, "turn", rect(s*.69 - .04, .78, s*.69 + .04, .83, .01), "front", M("amber"), .006)
    # bumpers and hooks
    box("fbumper", (0, car.Y(.07), .53), (1.62, .13, .15), M("trim_black"), .02)
    for s in (-1, 1):
        box("hook", (s*.42, car.Y(.02), .63), (.04, .07, .07), M("chrome"), .01)
        box("rbumper", (s*.62, car.Y(3.56), .52), (.40, .14, .14), M("trim_black"), .02)
    box("rbumper_c", (0, car.Y(3.55), .47), (.70, .08, .06), M("trim_black"), .01)
    # hood latches and hinges, wipers, mirrors, door seams, hinges and handles, tail lamps
    for s in (-1, 1):
        box("latch", (s*.535, car.Y(.62), 1.07), (.02, .05, .06), M("trim_black"), .005)
        box("hinge", (s*.40, car.Y(1.40), 1.15), (.09, .04, .02), M("trim_black"), .004)
        box("wiper", (s*.22, car.Y(1.50), 1.25), (.40, .015, .012), M("trim_black"), rot=(0, 0, s*.15))
        box("mount", (s*.74, car.Y(1.55), 1.12), (.03, .10, .05), M("trim_black"), .005)
        box("mirrorarm", (s*.79, car.Y(1.56), 1.22), (.12, .02, .02), M("trim_black"))
        box("mirror", (s*.86, car.Y(1.57), 1.26), (.05, .04, .16), M("trim_black"), .012)
        pl = "R" if s > 0 else "L"
        strip(car, T, "seam", [(1.46, 1.10), (1.46, .52), (2.50, .52), (2.56, .60), (2.56, 1.10)], .006, pl, M("seam"))
        strip(car, T, "seam", [(1.85, 1.13), (1.85, 1.70)], .008, pl, M("seam"))
        for z in (.70, 1.0):
            box("dhinge", (s*.72, car.Y(1.50), z), (.016, .07, .05), M("trim_black"), .004)
        box("handle", (s*.722, car.Y(2.40), 1.00), (.014, .10, .03), M("trim_black"), .004)
        decal(car, T, "tail", rect(s*.64 - .05, .70, s*.64 + .05, .92, .015), "rear", M("lamp_red"), .008)
    decal(car, T, "fuelcap", ellipse(2.95, .97, .045, .045, 12), "L", M("trim_black"), .004)
    box("carrier", (0, car.Y(BODY_END) - .03, .96), (.32, .06, .10), M("trim_black"), .01)
    cyl_obj("tire", R*.96, .23, (0, car.Y(3.75), .97), M("tire"), "Y", 28)
    box("plate", (-.45, car.Y(3.6), .55), (.30, .01, .15), M("plate"))
    for d in (AF, AR):
        cyl_obj("axle", .045, TRACK - .2, (0, car.Y(d), R), M("trim_black"), "X", 10)
    tires(car, (AF, AR), R, TW, TRACK)
    export("g_wrangler_b.glb")

# ================================================================== Suzuki Jimny JB43 (Roy's: gunmetal, flat rack + LED bar, snorkel, steel bumper)
def build_jimny():
    reset(); base_mats("#4A4C52")
    L = 3.675; car = Car(L)
    R, TW, TRACK = .355, .215, 1.36
    AF, AR = .66, .66 + 2.25
    BODY_END = 3.30
    ks = {
        "zb":   [(.14, .48), (.4, .40), (1.0, .30), (2.6, .30), (3.1, .38), (BODY_END, .42)],
        "zs":   [(.14, .90), (.22, .99), (.6, 1.05), (1.02, 1.09), (1.1, 1.10), (BODY_END, 1.10)],
        "zt":   [(.14, .90), (.22, .99), (.6, 1.05), (1.0, 1.105), (1.04, 1.14), (1.55, 1.60), (1.62, 1.635),
                 (3.18, 1.635), (3.26, 1.60), (BODY_END, 1.52)],
        "hw":   [(.14, .63), (.22, .67), (.6, .69), (1.0, .70), (BODY_END, .70)],
        "gw":   [(.14, .52), (.6, .58), (1.0, .60), (1.05, .58), (1.55, .60), (1.62, .615), (BODY_END, .615)],
        "sh":   [(.14, .02), (1.0, .02), (1.1, .07), (BODY_END, .07)],
        "rb":   [(.14, .04), (BODY_END, .04)],
        "rt":   [(.14, .02), (1.0, .02), (1.6, .07), (BODY_END, .07)],
        "crown": [(.14, .0), (.3, .015), (1.0, .015), (1.05, .0), (1.6, .02), (BODY_END, .02)],
    }
    body = loft(car, "body", ks, .14, BODY_END, .04, lambda d, r, s: "paint_body", extra_d=(1.0, 1.04, 1.55, 1.62, 3.18, 3.26))
    arch_cut(car, body, AF, .43, .70, .30, R + .03)
    arch_cut(car, body, AR, .43, .70, .30, R + .03)
    smooth(body)
    T = bvh(body)
    flare(car, "flare", AF, R + .03, .42, .49, .62, .80, 0, 180, M("paint_body"))
    flare(car, "flare", AR, R + .03, .42, .49, .62, .80, 0, 180, M("paint_body"))
    # glass (JB43 side view: door glass with a sloping front edge, big rear quarter glass), black B pillar
    decal(car, T, "glass", rounded([(-.52, 1.15), (.52, 1.15), (.56, 1.58), (-.56, 1.58)], .04), "front", M("glass"), .006)
    window(car, T, [(1.36, 1.16), (2.22, 1.16), (2.22, 1.57), (1.62, 1.57)], rr=.05)
    window(car, T, [(2.42, 1.16), (3.12, 1.16), (3.14, 1.52), (3.06, 1.57), (2.42, 1.57)], rr=.06)
    for pl in ("L", "R"):
        decal(car, T, "bpillar", rect(2.24, 1.12, 2.36, 1.60), pl, M("trim_black"), .004)
        strip(car, T, "seam", [(1.30, 1.10), (1.30, .42), (2.32, .42), (2.36, 1.10)], .006, pl, M("seam"))
        decal(car, T, "moulding", rect(.95, .50, 2.90, .55, .01), pl, M("plastic_dark"), .004)
    decal(car, T, "glass", rect(-.50, 1.16, .50, 1.50, .05), "rear", M("glass"), .006)
    # face: five slots, round lamps in square black housings, turn lamps, hood scoop
    decal(car, T, "grillebg", rect(-.29, .77, .29, .95, .02), "front", M("trim_black"), .004)
    for i in range(5):
        decal(car, T, "slat", rect((i - 2)*.10 - .017, .78, (i - 2)*.10 + .017, .94, .008), "front", M("paint_body"), .008)
    for s in (-1, 1):
        decal(car, T, "lamphouse", rect(s*.47 - .11, .76, s*.47 + .11, .96, .03), "front", M("trim_black"), .005)
        decal(car, T, "lamp", ellipse(s*.47, .86, .075, .075, 22), "front", M("headlight"), .010)
        decal(car, T, "turn", rect(s*.47 - .08, .68, s*.47 + .08, .72, .01), "front", M("amber"), .006)
        decal(car, T, "tail", rect(s*.63 - .05, .70, s*.63 + .05, .92, .015), "rear", M("lamp_red"), .008)
    box("scoop", (0, car.Y(.62), 1.07), (.32, .28, .07), M("paint_body"), .025)
    box("scoopmouth", (0, car.Y(.49), 1.08), (.24, .02, .03), M("trim_black"))
    # Roy's steel front bumper with winch and fog lamps
    box("fbumper", (0, car.Y(.09), .53), (1.50, .18, .22), M("trim_black"), .025)
    cyl_obj("winch", .07, .40, (0, car.Y(.02), .52), M("plastic_dark"), "X", 16)
    for s in (-1, 1):
        cyl_obj("fog", .04, .03, (s*.55, car.Y(.0) - .004, .55), M("headlight"), "Y", 16)
        box("hook", (s*.30, car.Y(.01), .45), (.05, .05, .06), M("chrome"), .01)
    box("rbumper", (0, car.Y(3.27), .46), (1.42, .12, .14), M("trim_black"), .02)
    cyl_obj("tire", R*.96, .21, (0, car.Y(3.56), .93), M("tire"), "Y", 28)
    # snorkel up the left A pillar
    tube("snorkel", [(-.73, car.Y(.85), .98), (-.76, car.Y(1.06), 1.08), (-.70, car.Y(1.50), 1.55), (-.66, car.Y(1.56), 1.68)],
         .045, M("trim_black"))
    box("snorkelhead", (-.66, car.Y(1.50), 1.72), (.11, .16, .10), M("trim_black"), .02)
    for s in (-1, 1):
        box("mirrorarm", (s*.74, car.Y(1.42), 1.18), (.10, .03, .03), M("trim_black"))
        box("mirror", (s*.80, car.Y(1.43), 1.20), (.05, .09, .14), M("paint_body"), .02)
        box("handle", (s*.704, car.Y(2.15), 1.0), (.012, .10, .03), M("trim_black"), .004)
        box("step", (s*.68, car.Y(1.78), .26), (.10, 1.05, .04), M("trim_black"), .01)
        box("wiper", (s*.22, car.Y(1.10), 1.16), (.42, .015, .012), M("trim_black"), rot=(0, 0, s*.15))
    # flat roof rack + LED bar
    for s in (-1, 1):
        tube("rackside", [(s*.60, car.Y(1.64), 1.69), (s*.60, car.Y(3.16), 1.69)], .018, M("trim_black"))
        for d in (1.75, 3.05):
            box("rackfoot", (s*.58, car.Y(d), 1.66), (.05, .06, .05), M("trim_black"))
    for i in range(7):
        tube("rackbar", [(-.60, car.Y(1.66 + i*.245), 1.69), (.60, car.Y(1.66 + i*.245), 1.69)], .012, M("trim_black"))
    box("ledbar", (0, car.Y(1.62), 1.71), (.95, .06, .06), M("trim_black"), .01)
    box("ledlens", (0, car.Y(1.59), 1.71), (.90, .01, .035), M("headlight"))
    for d in (AF, AR):
        cyl_obj("axle", .045, TRACK - .2, (0, car.Y(d), R), M("trim_black"), "X", 10)
    tires(car, (AF, AR), R, TW, TRACK)
    export("g_jimny_b.glb")

# ================================================================== CMC J Space van (2022 face; Roy's: white, black front bull bar)
def build_jspace():
    reset(); base_mats("#F0F1EE", "#8597A0")
    mat("grille_hex", "#3B3D40", .5, .2)
    L = 4.32; car = Car(L)
    R, TW, TRACK = .305, .19, 1.44
    F = .15                                   # the bull bar sticks out 15 cm in front of the van
    AF, AR = F + .74, F + .74 + 2.61
    BODY_END = L - .005
    ks = {
        "zb":   [(F, .34), (F + .3, .30), (AF, .28), (AR, .28), (BODY_END - .2, .32), (BODY_END, .36)],
        "zs":   [(F, .62), (F + .04, .80), (F + .10, .96), (F + .2, 1.02), (F + .5, 1.07), (F + .62, 1.10), (BODY_END, 1.08)],
        "zt":   [(F, .62), (F + .04, .80), (F + .10, .96), (F + .2, 1.02), (F + .5, 1.07), (F + .60, 1.10), (F + .66, 1.16),
                 (F + 1.22, 1.85), (F + 1.36, 1.93), (BODY_END - .1, 1.93), (BODY_END, 1.90)],
        "hw":   [(F, .79), (F + .08, .83), (F + .4, .84), (BODY_END - .1, .84), (BODY_END, .82)],
        "gw":   [(F, .70), (F + .5, .74), (F + .66, .74), (F + 1.3, .77), (BODY_END, .77)],
        "sh":   [(F, .02), (BODY_END, .02)],
        "rb":   [(F, .05), (BODY_END, .05)],
        "rt":   [(F, .04), (F + .6, .04), (F + 1.3, .09), (BODY_END, .09)],
        "crown": [(F, .0), (F + .2, .02), (F + .6, .02), (F + .66, .0), (F + 1.36, .02), (BODY_END, .02)],
    }
    body = loft(car, "body", ks, F, BODY_END, .04, lambda d, r, s: "plastic_dark" if 0 <= r <= 1 else "paint_body",
                extra_d=(F + .60, F + .66, F + 1.22, F + 1.36))
    arch_cut(car, body, AF, .37, .84, .28, R + .02)
    arch_cut(car, body, AR, .37, .84, .28, R + .02)
    smooth(body)
    T = bvh(body)
    # glass: deep windshield, front door glass with a sloping front corner, sliding-door glass, two quarter glasses
    decal(car, T, "wsrubber", rounded([(-.75, 1.13), (.75, 1.13), (.71, 1.86), (-.71, 1.86)], .05), "front", M("trim_black"), .003)
    decal(car, T, "glass", rounded([(-.73, 1.15), (.73, 1.15), (.69, 1.84), (-.69, 1.84)], .04), "front", M("glass"), .006)
    window(car, T, [(F + .86, 1.14), (F + 1.68, 1.14), (F + 1.68, 1.80), (F + 1.30, 1.80)], rr=.05)
    window(car, T, [(F + 1.80, 1.14), (F + 2.62, 1.14), (F + 2.62, 1.80), (F + 1.80, 1.80)], rr=.05)
    window(car, T, [(F + 2.72, 1.14), (F + 3.40, 1.14), (F + 3.40, 1.80), (F + 2.72, 1.80)], rr=.05)
    window(car, T, [(F + 3.48, 1.14), (F + 4.00, 1.14), (F + 3.98, 1.80), (F + 3.48, 1.80)], rr=.06)
    decal(car, T, "glass", rect(-.66, 1.30, .66, 1.82, .06), "rear", M("glass"), .006)
    # face: black hex grille between angular headlights, white bumper with dark intake and round fogs
    decal(car, T, "grille", [(-.42, .80), (.42, .80), (.46, 1.00), (-.46, 1.00)], "front", M("grille_hex"), .006)
    decal(car, T, "badge", [(-.07, .90), (0, .935), (.07, .90), (0, .865)], "front", M("chrome"), .012)
    for s in (-1, 1):
        decal(car, T, "headlight", [(s*.50, .86), (s*.78, .88), (s*.80, 1.01), (s*.50, 1.01)], "front", M("headlight"), .008)
        decal(car, T, "hlblack", [(s*.52, .88), (s*.62, .88), (s*.62, .99), (s*.52, .99)], "front", M("trim_black"), .011)
        decal(car, T, "fogring", ellipse(s*.62, .55, .075, .075, 18), "front", M("plastic_dark"), .005)
        decal(car, T, "fog", ellipse(s*.62, .55, .05, .05, 16), "front", M("headlight"), .008)
        decal(car, T, "tail", rect(s*.74 - .07, .98, s*.74 + .07, 1.42, .03), "rear", M("lamp_red"), .008)
    decal(car, T, "intake", rect(-.48, .62, .48, .72, .03), "front", M("trim_black"), .005)
    decal(car, T, "plate", rect(-.16, .47, .16, .57), "front", M("plate"), .008)
    decal(car, T, "rplate", rect(-.16, .76, .16, .86), "rear", M("plate"), .006)
    decal(car, T, "rhandle", rect(-.17, .93, .17, .97, .01), "rear", M("chrome"), .008)
    # Roy's black bull bar
    for s in (-1, 1):
        tube("bullbar", [(s*.55, car.Y(F) + .02, .36), (s*.55, car.Y(.04), .40), (s*.55, car.Y(.03), .70),
                         (s*.44, car.Y(.03), .74)], .025, M("trim_black"))
    tube("bullbar", [(-.44, car.Y(.03), .74), (.44, car.Y(.03), .74)], .025, M("trim_black"))
    tube("bullbar", [(-.55, car.Y(.04), .52), (.55, car.Y(.04), .52)], .02, M("trim_black"))
    box("rbumper", (0, car.Y(L - .06), .46), (1.62, .14, .20), M("plastic_dark"), .03)
    for s in (-1, 1):
        pl = "R" if s > 0 else "L"
        box("wiper", (s*.25, car.Y(F + .70), 1.17), (.55, .015, .012), M("trim_black"), rot=(0, 0, s*.12))
        box("mirrorarm", (s*.86, car.Y(F + .86), 1.14), (.06, .05, .04), M("trim_black"))
        box("mirror", (s*.92, car.Y(F + .86), 1.20), (.07, .08, .20), M("trim_black"), .02)
        box("handle", (s*.845, car.Y(F + 1.62), 1.02), (.014, .10, .03), M("trim_black"), .004)
        box("handle", (s*.845, car.Y(F + 1.86), 1.02), (.014, .10, .03), M("trim_black"), .004)
        decal(car, T, "rail", rect(F + 2.70, .99, F + 3.95, 1.03, .01), pl, M("trim_black"), .006)
        strip(car, T, "seam", [(F + .80, 1.10), (F + .80, .36), (F + 1.74, .36), (F + 1.74, 1.10)], .006, pl, M("seam"))
        strip(car, T, "seam", [(F + 2.68, 1.10), (F + 2.68, .36)], .006, pl, M("seam"))
        decal(car, T, "tailw", rect(s*.74 - .05, .92, s*.74 + .05, .97, .01), "rear", M("headlight"), .008)
    for d in (AF, AR):
        cyl_obj("axle", .04, TRACK - .2, (0, car.Y(d), R), M("trim_black"), "X", 10)
    tires(car, (AF, AR), R, TW, TRACK)
    export("g_jspace_b.glb")

# ================================================================== Toyota Corolla Altis E210 (silver)
def build_altis():
    reset(); base_mats("#AEB2B6", "#8597A0")
    L = 4.655; car = Car(L)
    R, TW, TRACK = .316, .205, 1.54
    AF, AR = .93, .93 + 2.70
    BODY_END = 4.64
    ks = {   # traced from the E210 sedan side view (getoutlines), 5 mm per pixel
        "zb":   [(.02, .30), (.25, .24), (AF, .21), (AR, .21), (4.4, .26), (BODY_END, .36)],
        "zs":   [(.02, .56), (.05, .66), (.10, .73), (.18, .78), (.40, .83), (.8, .89), (1.30, .93), (2.0, .95), (3.2, .98), (4.10, 1.0), (4.55, .99), (BODY_END, .94)],
        "zt":   [(.02, .56), (.05, .66), (.10, .73), (.18, .78), (.40, .83), (.8, .90), (1.28, .975), (1.33, 1.0), (2.05, 1.37),
                 (2.20, 1.405), (2.51, 1.425), (3.30, 1.395), (3.50, 1.33), (4.05, 1.10), (4.14, 1.07), (4.55, 1.05), (BODY_END, .97)],
        "hw":   [(.02, .56), (.05, .70), (.10, .77), (.18, .82), (.35, .865), (.6, .88), (.95, .89), (3.9, .89), (4.4, .87), (4.52, .83), (4.60, .78), (BODY_END, .74)],
        "gw":   [(.02, .40), (.4, .58), (1.28, .66), (1.33, .60), (2.2, .62), (3.3, .62), (4.05, .66), (4.14, .70), (BODY_END, .62)],
        "sh":   [(.02, .03), (1.28, .05), (1.33, .12), (4.05, .12), (4.14, .05), (BODY_END, .03)],
        "rb":   [(.02, .06), (BODY_END, .06)],
        "rt":   [(.02, .03), (1.3, .03), (2.2, .10), (3.3, .10), (4.0, .04), (BODY_END, .03)],
        "crown": [(.02, .0), (.3, .03), (1.28, .04), (1.33, .0), (2.5, .035), (3.3, .03), (4.08, .0), (4.16, .03), (BODY_END, .02)],
    }
    body = loft(car, "body", ks, .02, BODY_END, .04, lambda d, r, s: "paint_body", extra_d=(1.28, 1.33, 4.05, 4.14))
    arch_cut(car, body, AF, .35, .89, .30, R + .02)
    arch_cut(car, body, AR, .35, .89, .30, R + .02)
    smooth(body)
    T = bvh(body)
    # glass: raked windshield, three side glasses per side with chrome beltline, fastback rear glass
    decal(car, T, "glass", rounded([(-.68, 1.02), (.68, 1.02), (.54, 1.37), (-.54, 1.37)], .05), "front", M("glass"), .006)
    decal(car, T, "glass", rounded([(-.66, 1.11), (.66, 1.11), (.52, 1.36), (-.52, 1.36)], .05), "rear", M("glass"), .006)
    window(car, T, [(1.52, 1.0), (2.47, .99), (2.47, 1.37), (2.15, 1.39)], rr=.05)
    window(car, T, [(2.61, .99), (3.17, .99), (3.17, 1.38), (2.61, 1.39)], rr=.05)
    window(car, T, [(3.22, .99), (3.60, 1.0), (3.30, 1.36), (3.22, 1.36)], rr=.03)
    for pl in ("L", "R"):
        decal(car, T, "bpillar", rect(2.48, .99, 2.60, 1.40), pl, M("trim_black"), .004)
        decal(car, T, "cpillar", rect(3.18, .99, 3.21, 1.38), pl, M("trim_black"), .004)
        decal(car, T, "beltchrome", rect(1.55, .968, 3.62, .98), pl, M("chrome"), .006)
        strip(car, T, "seam", [(1.42, .95), (1.42, .28), (2.54, .28), (2.54, .97)], .006, pl, M("seam"))
        strip(car, T, "seam", [(2.54, .28), (3.45, .28), (3.62, .60), (3.62, .97)], .006, pl, M("seam"))
        decal(car, T, "rocker", rect(1.05, .22, 3.50, .27, .01), pl, M("trim_black"), .004)
    # face: swept headlights, slim upper grille, big trapezoid lower grille with fog bezels
    for s in (-1, 1):
        decal(car, T, "headlight", [(s*.36, .70), (s*.62, .69), (s*.80, .72), (s*.86, .77), (s*.62, .765), (s*.38, .76)], "front", M("headlight"), .008, step=.02)
        decal(car, T, "hlinner", [(s*.44, .71), (s*.62, .705), (s*.62, .745), (s*.45, .75)], "front", M("chrome"), .011, step=.02)
        decal(car, T, "hlside", [(.14, .73), (.34, .78), (.36, .80), (.10, .78)], "R" if s > 0 else "L", M("headlight"), .008, step=.02)
        decal(car, T, "tailside", [(4.30, .92), (4.56, .90), (4.56, .96), (4.34, .98)], "R" if s > 0 else "L", M("lamp_red"), .008, step=.02)
        decal(car, T, "fogbezel", [(s*.56, .36), (s*.74, .40), (s*.72, .52), (s*.52, .48)], "front", M("trim_black"), .006)
        decal(car, T, "tail", [(s*.42, .90), (s*.82, .88), (s*.86, .96), (s*.44, .98)], "rear", M("lamp_red"), .008)
    decal(car, T, "uppergrille", [(-.36, .70), (.36, .70), (.32, .75), (-.32, .75)], "front", M("trim_black"), .006)
    decal(car, T, "badge", ellipse(0, .725, .06, .04, 16), "front", M("chrome"), .010)
    decal(car, T, "lowergrille", [(-.46, .58), (.46, .58), (.38, .34), (-.38, .34)], "front", M("trim_black"), .006)
    decal(car, T, "plate", rect(-.165, .45, .165, .55), "front", M("plate"), .010)
    decal(car, T, "rplate", rect(-.165, .74, .165, .84), "rear", M("plate"), .006)
    decal(car, T, "trunkchrome", rect(-.40, .90, .40, .92), "rear", M("chrome"), .008)
    decal(car, T, "diffuser", rect(-.70, .32, .70, .42, .03), "rear", M("trim_black"), .005)
    for s in (-1, 1):
        box("mirrorarm", (s*.90, car.Y(1.58), 1.01), (.08, .06, .04), M("trim_black"))
        box("mirror", (s*.96, car.Y(1.58), 1.05), (.10, .12, .10), M("paint_body"), .03)
        for d in (2.30, 3.05):
            box("handle", (s*.885, car.Y(d), .93), (.014, .12, .025), M("chrome"), .004)
        box("wiper", (s*.28, car.Y(1.40), 1.02), (.55, .015, .012), M("trim_black"), rot=(0, 0, s*.1))
    box("fin", (0, car.Y(3.05), 1.43), (.05, .14, .04), M("trim_black"), .015)
    for d in (AF, AR):
        cyl_obj("axle", .04, TRACK - .2, (0, car.Y(d), R), M("trim_black"), "X", 10)
    tires(car, (AF, AR), R, TW, TRACK)
    export("g_altis_b.glb")

# ================================================================== Ford Kuga CX482 pre-facelift (white, 2024 model year in Taiwan)
def build_kuga():
    reset(); base_mats("#F3F4F1", "#5F7078")
    mat("oval", "#1D3E8A", .3, .3)
    L = 4.614; car = Car(L)
    R, TW, TRACK = .363, .225, 1.59
    AF, AR = .93, .93 + 2.71
    BODY_END = 4.60
    ks = {
        "zb":   [(.02, .40), (.3, .32), (AF, .27), (AR, .27), (4.35, .32), (BODY_END, .45)],
        "zs":   [(.02, .58), (.05, .70), (.10, .80), (.18, .87), (.35, .925), (.8, .97), (1.25, 1.03), (3.5, 1.08), (4.3, 1.11), (BODY_END, 1.10)],
        "zt":   [(.02, .58), (.05, .70), (.10, .80), (.18, .87), (.35, .925), (.8, .97), (1.22, 1.02), (1.30, 1.06), (2.00, 1.56), (2.35, 1.64),
                 (3.4, 1.63), (3.90, 1.58), (4.05, 1.52), (4.42, 1.20), (4.52, 1.14), (BODY_END, 1.10)],
        "hw":   [(.02, .66), (.05, .78), (.10, .845), (.18, .885), (.35, .92), (.9, .94), (3.9, .94), (4.4, .92), (4.52, .89), (BODY_END, .84)],
        "gw":   [(.02, .50), (.4, .66), (1.22, .70), (1.30, .66), (2.2, .70), (3.6, .70), (4.4, .68), (BODY_END, .66)],
        "sh":   [(.02, .03), (1.22, .05), (1.30, .10), (4.40, .10), (BODY_END, .05)],
        "rb":   [(.02, .07), (BODY_END, .07)],
        "rt":   [(.02, .03), (1.3, .03), (2.2, .09), (4.0, .09), (BODY_END, .04)],
        "crown": [(.02, .0), (.3, .03), (1.22, .04), (1.30, .0), (2.4, .025), (4.0, .02), (BODY_END, .0)],
    }
    body = loft(car, "body", ks, .02, BODY_END, .04, lambda d, r, s: "plastic_dark" if 0 <= r <= 2 else "paint_body",
                extra_d=(1.22, 1.30, 2.0, 4.05, 4.42))
    arch_cut(car, body, AF, .41, .94, .30, R + .02)
    arch_cut(car, body, AR, .41, .94, .30, R + .02)
    smooth(body)
    T = bvh(body)
    flare(car, "flare", AF, R + .02, .41, .47, .86, .965, 5, 175, M("plastic_dark"))
    flare(car, "flare", AR, R + .02, .41, .47, .86, .965, 5, 175, M("plastic_dark"))
    # glass: windshield, three side glasses with black pillars and chrome surround, tailgate glass
    decal(car, T, "glass", rounded([(-.70, 1.07), (.70, 1.07), (.61, 1.53), (-.61, 1.53)], .05), "front", M("glass"), .008, step=.03)
    decal(car, T, "glass", rounded([(-.60, 1.22), (.60, 1.22), (.54, 1.50), (-.54, 1.50)], .05), "rear", M("glass"), .006)
    window(car, T, [(1.62, 1.10), (2.50, 1.12), (2.50, 1.53), (2.02, 1.56)], frame=.022, mat_frame="chrome", rr=.05)
    window(car, T, [(2.62, 1.12), (3.36, 1.14), (3.36, 1.55), (2.62, 1.56)], frame=.022, mat_frame="chrome", rr=.05)
    window(car, T, [(3.42, 1.14), (3.98, 1.16), (3.98, 1.44), (3.70, 1.53), (3.42, 1.55)], frame=.022, mat_frame="chrome", rr=.05)
    for pl in ("L", "R"):
        decal(car, T, "bpillar", rect(2.51, 1.10, 2.61, 1.58), pl, M("trim_black"), .004)
        decal(car, T, "cpillar", rect(3.37, 1.12, 3.41, 1.57), pl, M("trim_black"), .004)
        decal(car, T, "dpillar", [(3.98, 1.14), (4.22, 1.16), (4.10, 1.50), (3.98, 1.53)], pl, M("trim_black"), .004)
        strip(car, T, "seam", [(1.58, 1.06), (1.58, .42), (2.56, .42), (2.56, 1.08)], .006, pl, M("seam"))
        strip(car, T, "seam", [(2.56, .42), (3.40, .42), (3.62, .62), (3.62, 1.10)], .006, pl, M("seam"))
    # face: trapezoid grille with chrome slats and the oval, swept headlights, vertical fog slots, skid plate
    decal(car, T, "grille", [(-.50, .78), (.50, .78), (.44, .50), (-.44, .50)], "front", M("trim_black"), .006)
    for i in range(5):
        z = .53 + i*.055; w = .44 + (z - .50)*.21
        decal(car, T, "slat", rect(-w + .02, z, w - .02, z + .014), "front", M("chrome"), .010)
    decal(car, T, "oval", ellipse(0, .735, .085, .033, 18), "front", M("oval"), .014)
    for s in (-1, 1):
        decal(car, T, "headlight", [(s*.48, .80), (s*.76, .80), (s*.90, .84), (s*.92, .89), (s*.70, .88), (s*.50, .86)], "front", M("headlight"), .008, step=.02)
        decal(car, T, "hlinner", [(s*.54, .815), (s*.72, .815), (s*.72, .855), (s*.55, .85)], "front", M("chrome"), .011, step=.02)
        decal(car, T, "hlside", [(.10, .84), (.34, .88), (.36, .91), (.08, .89)], "R" if s > 0 else "L", M("headlight"), .008, step=.02)
        decal(car, T, "tailside", [(4.25, 1.10), (4.56, 1.08), (4.56, 1.15), (4.30, 1.16)], "R" if s > 0 else "L", M("lamp_red"), .008, step=.02)
        decal(car, T, "fog", [(s*.62, .42), (s*.70, .44), (s*.76, .64), (s*.68, .62)], "front", M("trim_black"), .006)
        decal(car, T, "tail", [(s*.42, 1.08), (s*.84, 1.06), (s*.88, 1.16), (s*.46, 1.16)], "rear", M("lamp_red"), .008)
    decal(car, T, "skid", rect(-.45, .36, .45, .41, .02), "front", M("chrome"), .008)
    decal(car, T, "plate", rect(-.165, .40, .165, .50), "front", M("plate"), .010)
    decal(car, T, "rplate", rect(-.165, .78, .165, .88), "rear", M("plate"), .006)
    decal(car, T, "rbumper", rect(-.80, .40, .80, .58, .04), "rear", M("plastic_dark"), .005)
    decal(car, T, "rskid", rect(-.40, .42, .40, .46, .01), "rear", M("chrome"), .008)
    box("spoiler", (0, car.Y(4.08), 1.57), (1.30, .18, .04), M("paint_body"), .02)
    for s in (-1, 1):
        tube("rail", [(s*.58, car.Y(2.15), 1.66), (s*.60, car.Y(2.35), 1.69), (s*.60, car.Y(3.75), 1.67), (s*.58, car.Y(3.95), 1.62)],
             .018, M("trim_black"))
        box("mirrorarm", (s*.93, car.Y(1.62), 1.09), (.08, .07, .04), M("trim_black"))
        box("mirror", (s*1.00, car.Y(1.62), 1.13), (.14, .12, .11), M("paint_body"), .03)
        for d in (2.35, 3.25):
            box("handle", (s*.945, car.Y(d), 1.02), (.014, .13, .03), M("paint_body"), .005)
        box("wiper", (s*.30, car.Y(1.36), 1.07), (.6, .015, .012), M("trim_black"), rot=(0, 0, s*.1))
    for d in (AF, AR):
        cyl_obj("axle", .04, TRACK - .2, (0, car.Y(d), R), M("trim_black"), "X", 10)
    tires(car, (AF, AR), R, TW, TRACK)
    export("g_kuga_b.glb")



# ================================================================== CMC J Space, redrawn from Roy's front/side/top views (2026-12-22)
# Side view scale ~4.26 mm/px both ways (length 4165 mm, height 1955 mm). The bull bar is Roy's own add-on and is
# a separate part: build_jspace2(bar=False) gives the stock van of the drawing.
def build_jspace2(bar=True, out="g_jspace_b2.glb"):
    reset(); base_mats("#F0F1EE", "#5F7078")
    mat("grille_hex", "#3B3D40", .45, .35)
    F = .15 if bar else 0.0
    L = 4.165 + F; car = Car(L)
    R, TW, TRACK = .29, .185, 1.46
    AF, AR = F + .62, F + 3.38
    E = L - .004
    D = lambda d: F + d
    ks = {
        "zb":   [(D(0), .30), (D(.2), .31), (D(.45), .34), (D(3.9), .34), (E, .32)],
        "zs":   [(D(0), .70), (D(.05), .80), (D(.10), .92), (D(.20), 1.08), (D(.31), 1.19), (D(.48), 1.29), (D(1.0), 1.30),
                 (D(1.7), 1.33), (D(2.0), 1.36), (E, 1.36)],
        "zt":   [(D(0), .70), (D(.05), .80), (D(.10), .92), (D(.20), 1.08), (D(.31), 1.19), (D(.48), 1.29), (D(.99), 1.79),
                 (D(1.10), 1.90), (D(1.25), 1.947), (D(3.95), 1.947), (E, 1.90)],
        "hw":   [(D(0), .78), (D(.06), .82), (D(.2), .8425), (D(4.0), .8425), (E, .83)],
        "gw":   [(D(0), .70), (D(.48), .74), (D(1.0), .745), (E, .745)],
        "sh":   [(D(0), .015), (E, .015)],
        "rb":   [(D(0), .05), (E, .05)],
        "rt":   [(D(0), .04), (D(.48), .04), (D(1.1), .10), (E, .10)],
        "crown": [(D(0), .0), (D(.2), .015), (D(.48), .0), (D(1.25), .02), (E, .02)],
        "wt":   [(D(0), 0), (D(.99), 0), (D(1.10), .12), (E, .12)],
    }
    body = loft(car, "body", ks, D(0), E, .04, lambda d, r, s: "paint_body",
                extra_d=(D(.31), D(.48), D(.99), D(1.10), D(1.25), D(3.95)))
    arch_cut(car, body, AF, .34, .8425, .28, R + .01)
    arch_cut(car, body, AR, .34, .8425, .28, R + .01)
    smooth(body)
    T = bvh(body)
    # glass: windshield, front door glass with sloped front edge, sliding-door glass, quarter glass with a round rear corner
    decal(car, T, "wsrubber", rounded([(-.73, 1.29), (.73, 1.29), (.69, 1.81), (-.69, 1.81)], .05), "front", M("trim_black"), .003, step=.03)
    decal(car, T, "glass", rounded([(-.71, 1.31), (.71, 1.31), (.67, 1.79), (-.67, 1.79)], .04), "front", M("glass"), .007, step=.03)
    window(car, T, [(D(1.00), 1.33), (D(1.69), 1.34), (D(1.69), 1.82), (D(1.14), 1.82)], rr=.03)
    window(car, T, [(D(1.86), 1.36), (D(2.78), 1.36), (D(2.78), 1.82), (D(1.86), 1.82)], rr=.04)
    window(car, T, [(D(2.91), 1.36), (D(3.66), 1.36), (D(3.78), 1.46), (D(3.78), 1.82), (D(2.91), 1.82)], rr=.06)
    decal(car, T, "rearrubber", rect(-.68, 1.40, .68, 1.86, .06), "rear", M("trim_black"), .003)
    decal(car, T, "glass", rect(-.66, 1.42, .66, 1.84, .05), "rear", M("glass"), .006)
    # face: hex grille trapezoid with the badge, tall headlamps with an L-shaped light guide, black intake, round fogs
    decal(car, T, "grille", [(-.44, .85), (.44, .85), (.47, 1.175), (-.47, 1.175)], "front", M("grille_hex"), .006, step=.025)
    mat("grille_hi", "#8A8E92", .4, .35)
    for i in range(3):                                     # faceted 3D-diamond grille: lighter diamonds on the darker panel
        z = .905 + i*.09
        for j in range(-4, 5):
            x = j*.095 + (.0475 if i % 2 else 0)
            if abs(x) > .40 or (i == 1 and abs(x) < .1):
                continue
            decal(car, T, "hexhi", [(x - .042, z + .04), (x, z + .002), (x + .042, z + .04), (x, z + .078)], "front", M("grille_hi"), .009, step=.02)
    decal(car, T, "badge", [(-.075, 1.02), (0, 1.055), (.075, 1.02), (0, .985)], "front", M("chrome"), .013, step=.02)
    for s in (-1, 1):
        pl = "R" if s > 0 else "L"
        decal(car, T, "headlight", [(s*.49, .89), (s*.80, .89), (s*.835, .98), (s*.835, 1.20), (s*.49, 1.20)], "front", M("headlight"), .008, step=.025)
        decal(car, T, "drl", [(s*.49, 1.16), (s*.83, 1.16), (s*.83, 1.19), (s*.49, 1.19)], "front", M("chrome"), .011, step=.02)
        decal(car, T, "drl2", [(s*.49, .92), (s*.52, .92), (s*.52, 1.19), (s*.49, 1.19)], "front", M("chrome"), .011, step=.02)
        decal(car, T, "lampblack", ellipse(s*.69, 1.04, .045, .045, 14), "front", M("trim_black"), .010, step=.02)
        decal(car, T, "fogring", ellipse(s*.64, .47, .075, .075, 18), "front", M("trim_black"), .006)
        decal(car, T, "fog", ellipse(s*.64, .47, .048, .048, 16), "front", M("headlight"), .009)
        decal(car, T, "hlside", [(D(.10), .92), (D(.28), 1.08), (D(.30), 1.18), (D(.10), 1.0)], pl, M("headlight"), .008, step=.02)
        decal(car, T, "tail", rect(s*.77 - .07, .99, s*.77 + .07, 1.39, .02), "rear", M("lamp_red"), .008)
        decal(car, T, "tailside", rect(D(3.98), .99, D(4.14), 1.39, .02), pl, M("lamp_red"), .008, step=.02)
        decal(car, T, "tailw", rect(s*.77 - .05, 1.02, s*.77 + .05, 1.08, .01), "rear", M("headlight"), .010)
        decal(car, T, "rail", rect(D(2.92), 1.005, D(3.85), 1.035, .012), pl, M("trim_black"), .006)
        strip(car, T, "seam", [(D(.70), 1.29), (D(.70), .37), (D(2.90), .37), (D(2.90), 1.86)], .006, pl, M("seam"))
        strip(car, T, "seam", [(D(1.78), .37), (D(1.78), 1.86)], .006, pl, M("seam"))
        strip(car, T, "seam", [(D(1.56), .40), (D(1.56), .70), (D(1.76), .70)], .005, pl, M("seam"))
        decal(car, T, "sill", rect(D(.80), .34, D(3.05), .39, .01), pl, M("plastic_dark"), .004)
        box("handle", (s*.85, car.Y(D(1.92)), 1.12), (.014, .11, .03), M("trim_black"), .004)
        box("handle", (s*.85, car.Y(D(1.65)), 1.12), (.014, .11, .03), M("trim_black"), .004)
        box("mirrorarm", (s*.86, car.Y(D(.86)), 1.33), (.10, .06, .04), M("trim_black"))
        box("mirror", (s*.93, car.Y(D(.83)), 1.41), (.10, .12, .22), M("trim_black"), .025)
        box("wiper", (s*.25, car.Y(D(.52)), 1.33), (.6, .015, .012), M("trim_black"), rot=(0, 0, s*.1))
    decal(car, T, "intake", rect(-.41, .56, .41, .72, .03), "front", M("trim_black"), .006)
    decal(car, T, "lowlip", rect(-.78, .30, .78, .41, .03), "front", M("plastic_dark"), .005)
    decal(car, T, "plate", rect(-.17, .42, .17, .58), "front", M("plate"), .010)
    decal(car, T, "rplate", rect(-.17, .76, .17, .86), "rear", M("plate"), .006)
    decal(car, T, "rhandle", rect(-.18, .93, .18, .97, .01), "rear", M("chrome"), .009)
    decal(car, T, "rbumper", rect(-.82, .30, .82, .46, .03), "rear", M("plastic_dark"), .005)
    if bar:   # Roy's black bull bar
        mat("bullbar", "#1B1D1E", .5, .3)
        for s in (-1, 1):
            tube("bullbar", [(s*.55, car.Y(F) + .02, .36), (s*.55, car.Y(.04), .40), (s*.55, car.Y(.03), .70),
                             (s*.44, car.Y(.03), .74)], .025, M("bullbar"))
        tube("bullbar", [(-.44, car.Y(.03), .74), (.44, car.Y(.03), .74)], .025, M("bullbar"))
        tube("bullbar", [(-.55, car.Y(.04), .52), (.55, car.Y(.04), .52)], .02, M("bullbar"))
    for d in (AF, AR):
        cyl_obj("axle", .04, TRACK - .2, (0, car.Y(d), R), M("trim_black"), "X", 10)
    tires(car, (AF, AR), R, TW, TRACK)
    export(out)

def build_jspace2_nobar():
    build_jspace2(False, "g_jspace_b2_nobar.glb")


# ================================================================== Toyota RAV4 (XA50 hybrid) taxi, yellow with white front, from Roy's six views (2026-12-22)
# Side profile traced from the left view (3.10 mm/px along, 2.98 mm/px up), face and tail from the front/back views.
# Spec: 4600 x 1855 x 1685 mm, wheelbase 2690 mm. Yellow body, pearl-white front fascia and rear bumper, black arch and
# rocker cladding, silver side steps and skid plates, dark grey alloys (gear.rim), white taxi roof sign.
def frustum(name, c, bot, top, h, m):
    """four-sided frustum standing on c=(x, y, z): bot/top = (half x, half y)"""
    bm = bmesh.new(); x, y, z = c
    vs = [bm.verts.new((x + sx*w[0], y + sy*w[1], z + zz)) for zz, w in ((0, bot), (h, top))
          for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for i in range(4):
        j = (i + 1) % 4; bm.faces.new((vs[i], vs[j], vs[4 + j], vs[4 + i]))
    bm.faces.new(vs[:4][::-1]); bm.faces.new(vs[4:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = link(name, bm); assign(o, m); return o

def build_rav4taxi():
    reset(); base_mats("#ECA900", "#4F5E66")
    mat("paint_pearl", "#EDEDEA", .35, .4)
    mat("oval", "#1D3E8A", .3, .3)
    mat("sign_white", "#F4F4F0", .4)
    L = 4.60; car = Car(L)
    R, TW, TRACK = .365, .225, 1.61
    AF, AR = .93, .93 + 2.69
    E = L - .004
    ks = {
        "zb":   [(0, .26), (.40, .21), (.60, .20), (AR, .20), (4.15, .25), (4.40, .25), (E, .26)],
        "zs":   [(0, .90), (.06, .97), (.12, 1.00), (.25, 1.06), (.50, 1.13), (.90, 1.16), (1.25, 1.19), (1.36, 1.20),
                 (2.60, 1.20), (3.60, 1.23), (3.90, 1.27), (4.30, 1.20), (4.55, 1.15), (E, 1.12)],
        "zt":   [(0, .90), (.06, .97), (.12, 1.00), (.25, 1.06), (.50, 1.13), (.90, 1.16), (1.25, 1.19), (1.36, 1.21),
                 (1.49, 1.29), (1.61, 1.36), (1.86, 1.49), (2.11, 1.59), (2.30, 1.625), (2.50, 1.635), (3.60, 1.635),
                 (3.72, 1.625), (3.97, 1.60), (4.09, 1.56), (4.22, 1.45), (4.46, 1.26), (4.55, 1.17), (E, 1.13)],
        "hw":   [(0, .74), (.04, .84), (.12, .90), (.30, .9275), (4.35, .9275), (4.50, .90), (E, .84)],
        "gw":   [(0, .55), (.40, .68), (1.30, .72), (1.40, .68), (2.30, .62), (3.70, .62), (4.30, .60), (E, .58)],
        "sh":   [(0, .03), (1.30, .05), (1.40, .12), (4.30, .12), (E, .06)],
        "rb":   [(0, .07), (E, .07)],
        "rt":   [(0, .03), (1.36, .03), (2.30, .09), (4.00, .09), (E, .04)],
        "crown": [(0, .0), (.30, .03), (1.30, .04), (1.40, .0), (2.40, .02), (4.0, .02), (E, .0)],
    }
    def paint(d, r, s):
        if d == -1: return "paint_pearl"
        if d == 99: return "paint_body"
        if 0 <= r <= 1: return "plastic_dark"
        if d < .46 and r <= 5: return "paint_pearl"
        return "paint_body"
    body = loft(car, "body", ks, 0, E, .04, paint, extra_d=(.06, .12, .46, 1.36, 2.30, 3.60, 4.09, 4.22, 4.46))
    arch_cut(car, body, AF, .42, .9275, .30, R + .02)
    arch_cut(car, body, AR, .42, .9275, .30, R + .02)
    smooth(body)
    T = bvh(body)
    # squared black arch cladding (few segments = the angular RAV4 arches)
    flare(car, "flare", AF, R + .02, .42, .50, .86, .955, 0, 180, M("plastic_dark"), segs=8)
    flare(car, "flare", AR, R + .02, .42, .50, .86, .955, 0, 180, M("plastic_dark"), segs=8)
    # glass
    decal(car, T, "wsframe", rounded([(-.69, 1.20), (.69, 1.20), (.53, 1.61), (-.53, 1.61)], .06), "front", M("trim_black"), .004, step=.03)
    decal(car, T, "glass", rounded([(-.66, 1.22), (.66, 1.22), (.51, 1.59), (-.51, 1.59)], .05), "front", M("glass"), .008, step=.03)
    decal(car, T, "rwframe", rounded([(-.69, 1.15), (.69, 1.15), (.59, 1.54), (-.59, 1.54)], .06), "rear", M("trim_black"), .004)
    decal(car, T, "glass", rounded([(-.66, 1.17), (.66, 1.17), (.57, 1.52), (-.57, 1.52)], .05), "rear", M("glass"), .007)
    window(car, T, [(1.62, 1.20), (2.60, 1.20), (2.60, 1.575), (2.30, 1.585)], frame=.025, rr=.03)
    window(car, T, [(2.68, 1.20), (3.45, 1.22), (3.45, 1.585), (2.68, 1.585)], frame=.025, rr=.03)
    window(car, T, [(3.51, 1.225), (3.84, 1.255), (3.93, 1.48), (3.80, 1.56), (3.51, 1.575)], frame=.025, rr=.03)
    for pl in ("L", "R"):
        decal(car, T, "sail", [(1.44, 1.19), (1.63, 1.19), (1.62, 1.28)], pl, M("trim_black"), .004, step=.02)
        decal(car, T, "bpillar", rect(2.60, 1.18, 2.68, 1.62), pl, M("trim_black"), .004)
        decal(car, T, "cpillar", rect(3.45, 1.20, 3.51, 1.62), pl, M("trim_black"), .004)
        decal(car, T, "dpillar", [(3.92, 1.50), (4.15, 1.53), (4.09, 1.585), (3.84, 1.60)], pl, M("trim_black"), .004, step=.02)
        decal(car, T, "rocker", rect(1.32, .20, 3.22, .48), pl, M("plastic_dark"), .004)
        decal(car, T, "rclad", rect(4.02, .22, 4.60, .45), pl, M("plastic_dark"), .004)
        decal(car, T, "fclad", rect(.40, .22, .53, .40), pl, M("plastic_dark"), .004)
        strip(car, T, "seam", [(1.47, 1.18), (1.46, .50), (2.64, .50), (2.64, 1.19)], .006, pl, M("seam"))
        strip(car, T, "seam", [(2.64, .50), (3.15, .50), (3.30, .80), (3.55, 1.02), (3.58, 1.23)], .006, pl, M("seam"))
        decal(car, T, "hlside", [(.04, .90), (.26, .945), (.30, .975), (.08, .965)], pl, M("headlight"), .008, step=.015)
        decal(car, T, "tailside", [(4.36, 1.06), (4.59, 1.03), (4.59, 1.14), (4.40, 1.15)], pl, M("lamp_red"), .008, step=.02)
    decal(car, T, "fuel", rect(3.92, .93, 4.07, 1.05, .015), "L", M("seam"), .003)
    decal(car, T, "fuelin", rect(3.927, .937, 4.063, 1.043, .012), "L", M("paint_body"), .005)
    # face: black hex grille with chrome bars, Toyota oval, swept LED headlamps, fog pods, big lower intake, skid plate
    decal(car, T, "grille", [(-.43, .90), (.43, .90), (.58, .71), (.53, .625), (-.53, .625), (-.58, .71)], "front", M("trim_black"), .006, step=.03)
    for z in (.675, .725, .775, .825):
        w = .43 + (.90 - z)/(.90 - .71)*.15 if z > .71 else .56
        decal(car, T, "gbar", rect(-w + .04, z, w - .04, z + .013), "front", M("chrome"), .009, step=.02)
    decal(car, T, "emblem", ellipse(0, .885, .095, .068, 22), "front", M("chrome"), .012, step=.02)
    decal(car, T, "emblem", ellipse(0, .885, .072, .050, 20), "front", M("oval"), .015, step=.02)
    decal(car, T, "intake", [(-.55, .62), (.55, .62), (.79, .36), (-.79, .36)], "front", M("trim_black"), .006, step=.03)
    decal(car, T, "lip", rect(-.86, .28, .86, .37, .02), "front", M("plastic_dark"), .005)
    decal(car, T, "skid", [(-.62, .305), (.62, .305), (.58, .355), (-.58, .355)], "front", M("chrome"), .009, step=.02)
    decal(car, T, "plate", rect(-.21, .40, .21, .58), "front", M("plate"), .011)
    for s in (-1, 1):
        decal(car, T, "headlight", [(s*.49, .93), (s*.62, .95), (s*.80, 1.00), (s*.87, 1.04), (s*.90, .98), (s*.82, .86), (s*.64, .89), (s*.49, .905)],
              "front", M("headlight"), .008, step=.02)
        decal(car, T, "drl", [(s*.52, .935), (s*.80, 1.0), (s*.80, .985), (s*.52, .92)], "front", M("chrome"), .011, step=.015)
        decal(car, T, "hlpod", ellipse(s*.71, .935, .045, .028, 14), "front", M("trim_black"), .011, step=.015)
        decal(car, T, "fogpod", [(s*.73, .50), (s*.85, .53), (s*.87, .77), (s*.77, .74)], "front", M("trim_black"), .007, step=.02)
        decal(car, T, "fog", ellipse(s*.80, .64, .034, .03, 14), "front", M("headlight"), .010, step=.015)
    # tail: horizontal lamps, oval, plate, pearl-white bumper, black diffuser, skid, red reflectors
    for s in (-1, 1):
        decal(car, T, "tail", [(s*.42, 1.08), (s*.60, 1.13), (s*.84, 1.155), (s*.91, 1.12), (s*.89, 1.00), (s*.70, 1.02), (s*.42, 1.05)],
              "rear", M("lamp_red"), .008, step=.02)
        decal(car, T, "reflector", rect(s*.45 - (.20 if s < 0 else 0), .47, s*.45 + (.20 if s > 0 else 0), .49), "rear", M("lamp_red"), .010, step=.015)
    decal(car, T, "stop3", rect(-.15, 1.495, .15, 1.51), "rear", M("lamp_red"), .010, step=.012)
    decal(car, T, "remblem", ellipse(0, 1.04, .07, .05, 20), "rear", M("chrome"), .010, step=.015)
    decal(car, T, "remblem", ellipse(0, 1.04, .053, .036, 18), "rear", M("oval"), .013, step=.015)
    decal(car, T, "rplate", rect(-.235, .78, .235, .96), "rear", M("plate"), .009)
    strip(car, T, "seam", [(-.72, 1.15), (-.74, .60), (-.62, .56), (.62, .56), (.74, .60), (.72, 1.15)], .006, "rear", M("seam"))
    decal(car, T, "rbumper", rect(-.87, .40, .87, .62, .05), "rear", M("paint_pearl"), .005)
    decal(car, T, "diffuser", [(-.78, .29), (.78, .29), (.72, .43), (-.72, .43)], "rear", M("trim_black"), .007, step=.03)
    decal(car, T, "rskid", [(-.55, .30), (.55, .30), (.52, .355), (-.52, .355)], "rear", M("chrome"), .010, step=.02)
    box("rwiper", (-.08, car.Y(4.42), 1.27), (.40, .02, .02), M("trim_black"), rot=(0.9, 0, .15))
    box("spoiler", (0, car.Y(4.06), 1.585), (1.18, .20, .035), M("paint_body"), .015)
    # roof: black rails, white taxi sign on a yellow base
    for s in (-1, 1):
        tube("rail", [(s*.53, car.Y(1.98), 1.62), (s*.555, car.Y(2.12), 1.655), (s*.56, car.Y(3.85), 1.655), (s*.545, car.Y(4.00), 1.615)],
             .016, M("trim_black"))
        box("mirrorarm", (s*.88, car.Y(1.56), 1.20), (.10, .07, .045), M("trim_black"))
        box("mirror", (s*.955, car.Y(1.58), 1.26), (.12, .11, .15), M("paint_pearl"), .03)
        box("mirrorbase", (s*.955, car.Y(1.58), 1.19), (.12, .10, .025), M("trim_black"), .01)
        for d in (2.30, 3.18):
            box("handle", (s*.925, car.Y(d), 1.10), (.02, .13, .03), M("paint_body"), .006)
        tube("step", [(s*.86, car.Y(1.34), .27), (s*.95, car.Y(1.42), .25), (s*.95, car.Y(3.12), .25), (s*.86, car.Y(3.20), .27)],
             .026, M("chrome"))
        box("wiper", (s*.28, car.Y(1.33), 1.215), (.62, .015, .012), M("trim_black"), rot=(0, 0, s*.1))
    box("signbase", (0, car.Y(2.62), 1.650), (.34, .42, .04), M("paint_body"), .01)
    frustum("sign", (0, car.Y(2.62), 1.67), (.15, .19), (.09, .14), .13, M("sign_white"))
    for d in (AF, AR):
        cyl_obj("axle", .04, TRACK - .2, (0, car.Y(d), R), M("trim_black"), "X", 10)
    tires(car, (AF, AR), R, TW, TRACK)
    export("g_rav4taxi_b.glb")

# ================================================================== main
if __name__ == "__main__":
    for name in WANT:
        globals()["build_" + name]()
