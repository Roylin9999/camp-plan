"""Build g_altis (Toyota Corolla Altis E210, silver) and g_gigi1 (Zane Arts Gigi-1, sand) as GLB.
glTF axes: X = width, Y = up, Z = depth, front toward -Z, origin floor centre, metres."""
import numpy as np, trimesh, sys
from trimesh.visual.material import PBRMaterial
out = sys.argv[1]
def mat(name, rgb, metal=0.0, rough=0.7):
    c = [int(rgb[i:i+2],16)/255 for i in (1,3,5)]
    return PBRMaterial(name=name, baseColorFactor=c+[1.0], metallicFactor=metal, roughnessFactor=rough, doubleSided=True)
def M(v, f, m):
    t = trimesh.Trimesh(np.array(v,float), np.array(f), process=True)
    t.visual = trimesh.visual.TextureVisuals(material=m); return t
def loft(secs, cap=True):
    n = len(secs[0]); V = np.concatenate(secs); F = []
    for k in range(len(secs)-1):
        a, b = k*n, (k+1)*n
        for i in range(n):
            j = (i+1)%n; F += [[a+i, b+i, b+j], [a+i, b+j, a+j]]
    if cap:
        for s, rev in ((0, True), (len(secs)-1, False)):
            c = len(V); V = np.vstack([V, secs[s].mean(0)])
            for i in range(n):
                j = (i+1)%n; tri = [c, s*n+i, s*n+j]; F.append(tri[::-1] if rev else tri)
    return V, F
def oriented(m):
    # make normals point away from centroid of the mesh (all our lofts are convex-ish)
    m.fix_normals(); return m
def box(c, s, m, name=None):
    b = trimesh.creation.box(extents=s); b.apply_translation(c); b.visual = trimesh.visual.TextureVisuals(material=m); return b
def cyl_x(c, r, w, m, sec=28):
    t = trimesh.creation.cylinder(radius=r, height=w, sections=sec)
    t.apply_transform(trimesh.transformations.rotation_matrix(np.pi/2, [0,1,0])); t.apply_translation(c)
    t.visual = trimesh.visual.TextureVisuals(material=m); return t

# ---------------- Altis ----------------
def altis():
    body = mat('body_silver', '#C4C7CB', .65, .32); glass = mat('glass', '#20262C', .2, .1)
    black = mat('trim_black', '#141414', 0, .6); tire = mat('tire', '#1B1B1B', 0, .9); rim = mat('rim_silver', '#B8BCC0', .8, .3)
    lamp = mat('lamp_clear', '#E9EEF2', .3, .15); tail = mat('lamp_red', '#9E1414', .1, .3); plate = mat('plate', '#F2F2F2', 0, .5)
    L, W = 4.63, 1.78; z0 = -L/2
    N = 40
    def sect(z, yb, yt, hw, ex=4.6):
        t = np.linspace(0, 2*np.pi, N, endpoint=False)
        c, s = np.cos(t), np.sin(t)
        x = hw*np.sign(c)*np.abs(c)**(2/ex); y = (yb+yt)/2 + (yt-yb)/2*np.sign(s)*np.abs(s)**(2/ex)
        return np.c_[x, y, np.full(N, z)]
    # lower body stations: s from nose, bottom, top, half width
    st = [(0.00,.30,.60,.80),(0.06,.22,.70,.85),(0.18,.17,.77,.88),(0.50,.16,.83,.89),(0.95,.16,.89,.89),
          (1.45,.16,.95,.89),(1.80,.16,.99,.89),(2.6,.16,1.0,.89),(3.5,.16,1.0,.89),(3.95,.17,1.03,.885),
          (4.35,.19,1.03,.87),(4.55,.24,.98,.84),(4.63,.32,.88,.80)]
    secs = [sect(z0+s, b, t, h) for s, b, t, h in st]
    V, F = loft(secs); parts = [oriented(M(V, F, body))]
    # greenhouse (glass) sits on beltline
    gst = [(1.72,1.00,.02),(1.95,1.13,.0),(2.25,1.29,.0),(2.55,1.40,.0),(2.75,1.435,0),(3.25,1.43,0),(3.55,1.38,0),(3.80,1.24,0),(4.02,1.07,0),(4.12,1.02,0)]
    G = 30
    def gsect(z, yt):
        yb = .97; h = max(yt-yb, .02); t = np.linspace(0, np.pi, G)
        c, s = np.cos(t), np.sin(t)
        hw = .80 - .22*np.abs(s)**1.3  # tumblehome: narrower at roof
        x = hw*np.sign(c)*np.abs(c)**(2/3.5); y = yb + h*np.abs(s)**(2/3.5)
        return np.c_[x, y, np.full(G, z)]
    gsecs = [gsect(z0+s, yt) for s, yt, _ in gst]
    V, F = loft(gsecs); parts.append(oriented(M(V, F, glass)))
    # silver roof panel over the flat part + pillars
    def band(z, yt, k=1.012, a=.62):
        sec = gsect(z, yt); keep = sec[:, 1] > yt - (yt-.97)*(1-a)
        sec = sec[keep]; sec[:, 0] *= k; sec[:, 1] = .97 + (sec[:, 1]-.97)*k; return sec
    rz = [(2.50,1.395),(2.75,1.435),(3.25,1.43),(3.45,1.40)]
    rs = [band(z0+s, yt) for s, yt in rz]; n = min(len(r) for r in rs)
    rs = [r[np.linspace(0, len(r)-1, n).astype(int)] for r in rs]
    V, F = loft(rs, cap=False); F2 = F + [f[::-1] for f in F]; parts.append(M(V, F2, body))
    # B pillars + side window lower trim (black)
    for sx in (-1, 1):
        parts.append(box([sx*.80, .975, z0+2.9], [.025, .025, 2.2], black))
    # wheels: 205/55R16, wheelbase 2700, track ~1530
    for zz in (z0+.94, z0+.94+2.70):
        for sx in (-1, 1):
            parts.append(cyl_x([sx*.79, .316, zz], .316, .205, tire))
            parts.append(cyl_x([sx*.895, .316, zz], .215, .012, rim, 10))
            t = np.linspace(-np.arccos((.16-.316)/.37), np.arccos((.16-.316)/.37), 24)
            pts = [[sx*.892, .316+.37*np.cos(a), zz+.37*np.sin(a)] for a in t]; c = [sx*.892, .16, zz]
            v = [c]+pts; f = [[0, i, i+1] for i in range(1, len(pts))]
            parts.append(M(v, f, black))   # arch shadow
    # front: headlights, grille, plate
    for sx in (-1, 1):
        parts.append(box([sx*.58, .69, z0+.10], [.40, .06, .16], lamp))
        parts.append(box([sx*.64, .90, z0+4.55], [.32, .08, .14], tail))
        parts.append(box([sx*.56, .38, z0+.08], [.16, .05, .05], black))   # fog bezels
    parts.append(box([0, .48, z0+.015], [1.0, .18, .05], black))           # big lower grille
    parts.append(box([0, .64, z0+.04], [.50, .04, .05], black))            # upper slit
    parts.append(box([0, .47, z0-.015], [.52, .11, .02], plate))
    parts.append(box([0, .72, z0+4.60], [.52, .11, .03], plate))
    parts.append(box([0, .90, z0+4.585], [.62, .04, .05], tail))            # light bar
    # mirrors, handles
    for sx in (-1, 1):
        parts.append(box([sx*.91, 1.03, z0+1.95], [.15, .10, .16], body))
        parts.append(box([sx*.985, 1.03, z0+1.95], [.01, .08, .13], black))
        for zz in (2.45, 3.35):
            parts.append(box([sx*.893, .90, z0+zz], [.012, .025, .13], black))
    return parts

# ---------------- Gigi-1 ----------------
def gigi():
    fab = mat('fabric', '#CBB592', 0, .9); door_m = mat('fabric_door', '#B09A76', 0, .9)
    pole = mat('pole', '#8C8F93', .8, .35); skirt = mat('skirt_keep', '#9E8C6E', 0, .95)
    H = 2.2
    base = [(2.5,-1.1),(2.5,1.1),(1.5,2.0),(-1.5,2.0),(-2.5,1.1),(-2.5,-1.1),(-1.5,-2.0),(1.5,-2.0)]
    B = [np.array([x, 0., z]) for x, z in base]; A = np.array([0, H, 0])
    SH = {+1: np.array([2.05, 1.08, 0.]), -1: np.array([-2.05, 1.08, 0.])}  # extension-pole shoulders
    V, F = [], []
    def tri(a, b, c): i = len(V); V.extend([a, b, c]); F.append([i, i+1, i+2])
    # front face (B[7]->B[6]) with door hole, panel normal toward -z
    def P(u, s):
        return (1-s)*np.array([u, 0, -2.0]) + s*A
    BL, BR = (-1.5, 0), (1.5, 0); dBL, dBR = (-.7, 0), (.7, 0); s_top = .72; dTL, dTR = (-.25, s_top), (.25, s_top)
    def Q(p): u, s = p; return P(u*(1 if s == 0 else 1), s) if s == 0 else (1-s)*np.array([u/(1-s), 0, -2.0]) + s*A
    # use explicit coords: point with face-width coordinate u at fraction s: base u' = u/(1-s)
    for a, b, c in [(BL, dTL, dBL), (BL, (0, 1), dTL), (dTL, (0, 1), dTR), (dTR, BR, dBR), (dTR, (0, 1), BR)]:
        pts = [A if p == (0, 1) else Q(p) for p in (a, b, c)]; tri(*pts)
    # other faces
    for i in range(8):
        a, b = B[i], B[(i+1) % 8]
        if i == 6: continue  # front handled
        if i == 0:   # right end: shoulder hip
            s = SH[1]; tri(a, b, s); tri(b, A, s); tri(a, s, A)
        elif i == 4:
            s = SH[-1]; tri(a, b, s); tri(b, A, s); tri(a, s, A)
        else:
            tri(a, b, A)
    shell = M(V, F, fab); shell.fix_normals()
    door = [Q(dBL), Q(dBR), Q(dTR), Q(dTL)]
    off = np.array([0, .012, -.012]); dv = [p + off for p in door]
    dm = M(dv, [[0, 1, 2], [0, 2, 3]], door_m)
    parts = {'shell': shell, 'door_front': dm}
    # poles
    parts['pole_c'] = trimesh.creation.cylinder(radius=.016, height=H-.02, sections=12); parts['pole_c'].apply_translation([0, (H-.02)/2, 0])
    for k, s in SH.items():
        p = trimesh.creation.cylinder(radius=.008, height=1.0, sections=8); p.apply_translation([s[0], .5, 0]); parts['pole_%s' % ('R' if k > 0 else 'L')] = p
    for k in [x for x in parts if x.startswith('pole')]: parts[k].visual = trimesh.visual.TextureVisuals(material=pole)
    # skirt band around the base
    sk = []
    for i in range(8):
        a, b = B[i], B[(i+1) % 8]
        for sgn in (0,):
            pass
    up = lambda p, t: p + (A - p)*t
    SV, SF = [], []
    for i in range(8):
        a, b = B[i], B[(i+1) % 8]; a2, b2 = up(a, .06), up(b, .06)
        k = len(SV); SV += [a*1.004, b*1.004, b2*1.004+[0,0,0], a2*1.004]; SF += [[k, k+1, k+2], [k, k+2, k+3]]
    parts['skirt'] = M(SV, SF, skirt)
    # top vent visor (front & back) near apex
    for zs, nm in ((-1, 'vent_f'), (1, 'vent_b')):
        c = up(np.array([0, 0, 2.0*zs]), .82); v = trimesh.creation.box(extents=[.32, .05, .14]); v.apply_translation(c + [0, .03, .06*zs]); v.visual = trimesh.visual.TextureVisuals(material=fab); parts[nm] = v
    return parts

sc = trimesh.Scene()
for i, p in enumerate(altis()): sc.add_geometry(p, node_name='p%d' % i, geom_name='p%d' % i)
sc.export(out + '/g_altis.glb'); print('altis', sc.bounds)
sc2 = trimesh.Scene()
for k, p in gigi().items(): sc2.add_geometry(p, node_name=k, geom_name=k)
sc2.export(out + '/g_gigi1.glb'); print('gigi', sc2.bounds)
