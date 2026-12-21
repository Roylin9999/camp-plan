"""Build gear models in Blender (bpy) and export them as GLB.
Usage: python3 tools/blender_gear.py <out_dir> [woodpile cooler45 thor75]
Blender axes: X = width, Z = up, Y = depth with the front toward -Y. The glTF exporter turns this
into the site's convention (Y up, front toward glTF -Z, which is Blender +Y) in metres.
Plain colour materials only (no image textures), so they render the same on every device."""
import bpy, bmesh, math, random, sys, os
from mathutils import Vector, Matrix

OUT = sys.argv[1]
WANT = sys.argv[2:] or ["woodpile", "cooler45", "thor75", "sofa"]
# glTF export maps Blender +Y to glTF -Z. The site treats glTF -Z as the front, so the front faces Blender +Y.
FRONT = 1

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)

_mats = {}
def mat(name, hexrgb, rough=.7, metal=0.0):
    if name in _mats: return _mats[name]
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    c = [int(hexrgb[i:i+2], 16)/255 for i in (1, 3, 5)]
    lin = [x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4 for x in c]
    b.inputs["Base Color"].default_value = (*lin, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    _mats[name] = m
    return m

def assign(o, m):
    o.data.materials.clear(); o.data.materials.append(m)

def bevel(o, w, seg=2):
    md = o.modifiers.new("bev", "BEVEL"); md.width = w; md.segments = seg; md.limit_method = "ANGLE"

def apply_all(o):
    bpy.context.view_layer.objects.active = o
    for md in list(o.modifiers):
        bpy.ops.object.modifier_apply(modifier=md.name)

def cube(name, size, loc, m, bev=0.0, seg=2):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object; o.name = name; o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    if bev: bevel(o, bev, seg); apply_all(o)
    assign(o, m); return o

def cyl(name, r, depth, loc, m, axis="X", verts=16, rot_extra=0.0):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=depth, location=loc)
    o = bpy.context.object; o.name = name
    if axis == "X": o.rotation_euler = (0, math.pi/2, rot_extra)
    elif axis == "Y": o.rotation_euler = (math.pi/2, rot_extra, 0)
    bpy.ops.object.transform_apply(rotation=True)
    assign(o, m); return o

def taper_box(name, w0, d0, w1, d1, h, z0, m, bev=0.0):
    """box whose bottom is w0×d0 and top is w1×d1"""
    bm = bmesh.new()
    vs = [bm.verts.new((sx*w/2, sy*d/2, z)) for (w, d, z) in ((w0, d0, z0), (w1, d1, z0+h))
          for (sx, sy) in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for f in ((0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
        bm.faces.new([vs[i] for i in f])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(o)
    if bev: bevel(o, bev, 2); apply_all(o)
    assign(o, m); return o

def join_by_material():
    """one mesh per material: small files, and the page has nothing left to batch"""
    groups = {}
    for o in list(bpy.context.scene.objects):
        if o.type == "MESH": groups.setdefault(o.data.materials[0].name, []).append(o)
    for mname, objs in groups.items():
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs: o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        if len(objs) > 1: bpy.ops.object.join()
        objs[0].name = mname

def export(name):
    join_by_material()
    bpy.ops.object.select_all(action="SELECT")
    path = os.path.join(OUT, name)
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=False,
                              export_apply=True, export_yup=True, export_materials="EXPORT")
    print("wrote", path, os.path.getsize(path))

# ---------------------------------------------------------------- woodpile
def prism(name, pts, length, x, mats, flat_edges=()):
    """extrude a 2D outline (y, z) along X. mats = (side, cap, flat); edges listed in flat_edges get the flat material"""
    bm = bmesh.new(); n = len(pts)
    a = [bm.verts.new((x - length/2, py, pz)) for py, pz in pts]
    b = [bm.verts.new((x + length/2, py, pz)) for py, pz in pts]
    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new((a[i], a[j], b[j], b[i])); f.material_index = 2 if i in flat_edges else 0; f.smooth = i not in flat_edges
    bm.faces.new(a[::-1]).material_index = 1
    bm.faces.new(b).material_index = 1
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for m in mats: me.materials.append(m)
    o = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(o)
    return o

def woodpile():
    """10 logs about 50 cm long (round, half-split and quarter-split) in a 4-3-2-1 triangle stack, 52 × 39 × 35 cm."""
    reset(); random.seed(11)
    barks = [mat("bark1", "#4A3322", .95), mat("bark2", "#5A3E28", .95), mat("bark3", "#3E2B1D", .95)]
    end = mat("wood_end", "#C99B62", .85); split = mat("wood_split", "#B88654", .9)
    ring = mat("wood_ring", "#8A6440", .9)
    r = .047; L = .50; rows = [4, 3, 2, 1]; k = 0
    kinds = ["round", "half", "round", "quarter", "round", "half", "round", "round", "half", "round"]
    for row, n in enumerate(rows):
        zc = r + row * r * 1.70
        for i in range(n):
            y = (i - (n-1)/2) * r * 2.04 + random.uniform(-.004, .004)
            x = random.uniform(-.015, .015); ll = L + random.uniform(-.035, .02)
            rr = r * random.uniform(.92, 1.05); kind = kinds[k]
            jag = lambda: rr * random.uniform(.93, 1.04)
            if kind == "round":
                N = 12; pts = [(y + jag()*math.cos(2*math.pi*t/N), zc + jag()*math.sin(2*math.pi*t/N)) for t in range(N)]
                flat = ()
            elif kind == "half":   # flat split face up, sitting a little lower
                N = 8; spin = random.uniform(-.25, .25)
                arc = [(math.pi + math.pi*t/(N-1)) + spin for t in range(N)]
                pts = [(y + jag()*math.cos(t), zc + .01 + jag()*math.sin(t)) for t in arc]
                flat = (N-1,)
            else:                  # quarter wedge, bark on the outside, two split faces
                spin = random.uniform(0, 2*math.pi); N = 5
                arc = [spin + (math.pi/2)*t/(N-1) for t in range(N)]
                c = (y - .35*rr*math.cos(spin + math.pi/4), zc - .35*rr*math.sin(spin + math.pi/4))
                pts = [(c[0] + 1.3*jag()*math.cos(t), c[1] + 1.3*jag()*math.sin(t)) for t in arc] + [c]
                flat = (N-1, N)
            prism(f"log{k}", pts, ll, x, (barks[k % 3], end, split), flat)
            if kind == "round":   # darker growth ring on the cut ends
                for s in (-1, 1):
                    cyl(f"ring{k}{s}", rr*.45, .004, (x + s*(ll/2), y, zc), ring, "X", verts=10)
            k += 1
    export("g_woodpile_b.glb")

# ---------------------------------------------------------------- cooler
def cooler45():
    """SANSUI 45L compressor fridge, 71.1 × 46 × 50.6 cm with wheels and pull handle.
    Dark grey body, light grey lid band, black control panel on the front right."""
    reset()
    body = mat("body_darkgrey", "#3C4246", .55); lid = mat("lid_grey", "#8C9295", .5)
    lidtop = mat("lid_top", "#34393C", .6); black = mat("trim_black", "#151718", .6)
    panel = mat("panel_black", "#0E1011", .35); screen = mat("screen_blue", "#2D8FD0", .25)
    tire = mat("tire", "#121314", .9); hub = mat("hub_grey", "#6B7175", .45)
    alu = mat("handle_alu", "#8D9397", .35, .6); vent = mat("vent", "#202325", .8)
    W, D, H = .711, .46, .506
    wheel_r = .065
    # main tub (sits a little above ground on feet and wheels)
    cube("tub", (W - .05, D, H - .1), (0, 0, .03 + (H - .1)/2), body, bev=.03, seg=3)
    # lid: light grey band plus a darker recessed top
    cube("lid_band", (W - .04, D + .01, .05), (0, 0, H - .07 + .025), lid, bev=.018, seg=3)
    cube("lid_top", (W - .12, D - .08, .02), (0, 0, H - .015), lidtop, bev=.008)
    # lid hinge strip and front latch grip
    cube("grip", (.24, .03, .025), (-.06, FRONT*(D/2 + .006), H - .06), black, bev=.008)
    # control panel on the front right
    cube("panel", (.15, .012, .09), (W/2 - .14, FRONT*(D/2 + .003), H*.55), panel, bev=.006)
    cube("screen", (.06, .004, .03), (W/2 - .15, FRONT*(D/2 + .01), H*.57), screen)
    for i in range(3):
        cyl(f"btn{i}", .007, .006, (W/2 - .19 + i*.035, FRONT*(D/2 + .01), H*.52), lid, "Y", verts=10)
    # side vents (left and right ends)
    for s in (-1, 1):
        for j in range(5):
            cube(f"vent{s}{j}", (.006, .2, .012), (s*(W/2 - .022), 0, .14 + j*.03), vent)
        # moulded side handles
        cube(f"sidehandle{s}", (.03, .16, .035), (s*(W/2 - .012), 0, H - .12), black, bev=.01)
    # wheels on the right end, foot pads on the left end
    for y in (-1, 1):
        cyl(f"wheel{y}", wheel_r, .045, (W/2 - .075, y*(D/2 - .01), wheel_r), tire, "Y", verts=20)
        cyl(f"hub{y}", wheel_r*.55, .05, (W/2 - .075, y*(D/2 - .01), wheel_r), hub, "Y", verts=16)
        cube(f"foot{y}", (.06, .06, .03), (-W/2 + .07, y*(D/2 - .07), .015), black, bev=.008)
    # telescopic pull handle retracted on the wheel end
    for y in (-1, 1):
        cube(f"bar{y}", (.022, .022, .36), (W/2 - .005, y*.15, .18 + .18), alu, bev=.004)
    cube("pullgrip", (.04, .34, .03), (W/2 - .005, 0, H + .02), black, bev=.01)
    export("g_cooler45_b.glb")

# ---------------------------------------------------------------- THOR 75L
def thor75():
    """THOR 75L storage box, 70.8 × 43.4 × 38.4 cm, black PP with ribbed sides,
    grooved stacking lid and chunky end handles, white THOR mark on the long sides."""
    reset()
    pp = mat("pp_black", "#1E1F20", .62); lidm = mat("lid_black", "#252627", .58)
    dark = mat("groove", "#121313", .7); white = mat("logo_white", "#E8E8E4", .5)
    W, D, H = .708, .434, .384
    lid_h = .055
    # tapered tub: narrower at the bottom
    taper_box("tub", W - .07, D - .06, W - .02, D - .015, H - lid_h, 0, pp, bev=.012)
    # vertical ribs on the long sides and ends
    for s in (-1, 1):
        for i in range(-3, 4):
            if i == 0: continue
            x = i * .085
            taper_box(f"ribL{s}{i}", .025, .01, .025, .01, H - lid_h - .05, .02, pp).location = (x, s*(D/2 - .022), 0)
        for j in (-1, 1):
            taper_box(f"ribE{s}{j}", .01, .025, .01, .025, H - lid_h - .05, .02, pp).location = (s*(W/2 - .03), j*.11, 0)
    # lid: overhanging rim with stacking grooves on top
    cube("lid", (W, D, lid_h), (0, 0, H - lid_h/2), lidm, bev=.012, seg=2)
    for i in (-1, 1):
        cube(f"groove{i}", (W - .16, .03, .008), (0, i*.11, H + .001), dark)
    for i in (-1, 1):
        cube(f"grooveX{i}", (.03, D - .14, .008), (i*.24, 0, H + .001), dark)
    # chunky end handles under the lid
    for s in (-1, 1):
        cube(f"handle{s}", (.05, .2, .045), (s*(W/2 - .005), 0, H - lid_h - .04), pp, bev=.014)
        cube(f"handlegap{s}", (.02, .15, .025), (s*(W/2 - .03), 0, H - lid_h - .055), dark)
    # white THOR mark on the front and back long sides (simple letter bars)
    for s in (-1, 1):
        y = s*.201
        x0 = -.1; lh = .07; z0 = .14
        bars = [  # T
                  (x0, .05, .012, z0 + lh - .006), (x0, .012, lh, z0 + lh/2),
                  # H
                  (x0 + .06, .012, lh, z0 + lh/2), (x0 + .1, .012, lh, z0 + lh/2), (x0 + .08, .04, .012, z0 + lh/2),
                  # O
                  (x0 + .14, .012, lh, z0 + lh/2), (x0 + .18, .012, lh, z0 + lh/2),
                  (x0 + .16, .04, .012, z0 + lh - .006), (x0 + .16, .04, .012, z0 + .006),
                  # R
                  (x0 + .22, .012, lh, z0 + lh/2), (x0 + .24, .04, .012, z0 + lh - .006),
                  (x0 + .24, .04, .012, z0 + lh/2), (x0 + .258, .012, lh/2, z0 + lh*.75),
                  (x0 + .25, .012, lh/2, z0 + lh/4)]
        for n, (x, w, h, z) in enumerate(bars):
            cube(f"logo{s}{n}", (w, .004, h), ((-x if s == FRONT else x), y, z), white)
    export("g_thor75_b.glb")

# ---------------------------------------------------------------- TAKIBI two-seat air sofa bed
def sofa():
    """TAKIBI 云境 double air sofa bed, 200 × 160 × 65 cm, black TPU.
    30 cm drop-stitch base mattress; on top an H-shaped inflatable back (186 × 100 × 35 cm):
    a back bar along the middle and an arm at each end, so both 60 cm deep sides are seats."""
    reset()
    tpu = mat("tpu_black", "#1D1E20", .45); seam = mat("seam", "#0C0D0E", .7)
    side = mat("tpu_side", "#2A2B2E", .5); valve = mat("valve_grey", "#77797C", .4)
    W, D, T, H = 2.0, 1.6, .30, .65
    cube("base", (W, D, T), (0, 0, T/2), tpu, bev=.07, seg=4)
    # drop-stitch channels on top of the mattress, running front to back
    for i in range(1, 10):
        x = -W/2 + i*W/10
        cube(f"chan{i}", (.008, D - .16, .006), (x, 0, T + .001), seam)
    # weld seam around the side wall
    cube("band", (W + .004, D + .004, .025), (0, 0, T*.5), side, bev=.01)
    # H-shaped back: middle bar plus an arm at each end
    bh = H - T
    cube("backbar", (1.86 - .28, .30, bh), (0, 0, T + bh/2), tpu, bev=.08, seg=4)
    for s in (-1, 1):
        cube(f"arm{s}", (.16, 1.0, bh), (s*(.93 - .08), 0, T + bh/2), tpu, bev=.07, seg=4)
    # seams along the top of the back and arms
    cube("backseam", (1.86 - .44, .006, .006), (0, 0, H + .001), seam)
    for s in (-1, 1):
        cube(f"armseam{s}", (.006, .84, .006), (s*.85, 0, H + .001), seam)
    # valves on one end of the base and the back bar
    cyl("valve1", .03, .02, (W/2 + .005, .5, T*.55), valve, "X", verts=14)
    cyl("valve2", .025, .02, (.6, .155, T + bh*.5), valve, "Y", verts=14)
    export("g_sofa_b.glb")

for name in WANT:
    globals()[name]()
