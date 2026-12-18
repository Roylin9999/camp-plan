"""Split a Tripo Bunker 650 GLB into shell + door_floor + door panels filling each through-opening.
Usage: bunker_split.py in.glb out.glb preview.png"""
import sys, numpy as np, trimesh
from trimesh.visual.material import PBRMaterial
from scipy import ndimage
src, out, prev = sys.argv[1:4]
m = trimesh.load(src).to_geometry()
# scale to metres: length 6.5 along Z, origin floor centre
c = m.bounds.mean(0); m.apply_translation([-c[0], -m.bounds[0,1], -c[2]])
m.apply_scale(6.5 / m.extents[2])
# Tripo's +Z end is the entrance next to the wide side doors: turn it to face -Z (site convention)
m.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [0,1,0]))
b = m.bounds; H = b[1,1]
print('extents', m.extents.round(3))

# ---- floor sheet: near-horizontal faces in the bottom slab
fc, fn = m.triangles_center, m.face_normals
vy = m.vertices[m.faces][:,:,1].max(1)
floor = (vy < 0.13) & (np.abs(fn[:,1]) > 0.6)
print('floor faces', floor.sum(), 'of', len(fn))
# ---- roof skylight: cut a panel out of the roof (both skin layers) near the front, on the ridge
SKY = dict(x=(-0.55, 0.55), z=(-1.75, -0.95), y=1.9)
rest = m.submesh([np.where(~floor)[0]], append=True)
outside = []
for normal, origin in [([1,0,0],[SKY['x'][0],0,0]), ([-1,0,0],[SKY['x'][1],0,0]), ([0,0,1],[0,0,SKY['z'][0]]),
                       ([0,0,-1],[0,0,SKY['z'][1]]), ([0,1,0],[0,SKY['y'],0])]:
    outside.append(rest.slice_plane(origin, -np.array(normal)))
    rest = rest.slice_plane(origin, normal)
sk = rest
shell = trimesh.util.concatenate([o for o in outside if len(o.faces)])
print('skylight faces', len(sk.faces), 'uv', sk.visual.uv is not None and len(sk.visual.uv) == len(sk.vertices))
fl = m.submesh([np.where(floor)[0]], append=True)
tex = m.visual.material
def renamed(mesh, name):
    mt = mesh.visual.material.copy(); mt.name = name; mt.doubleSided = True; mesh.visual.material = mt; return mesh
shell = renamed(shell, 'fabric_keep_shell'); fl = renamed(fl, 'groundsheet_keep'); sk = renamed(sk, 'skylight_keep')

# ---- door panels: raycast through each wall, fill where rays pass straight through
door_mat = PBRMaterial(name='fabric_door', baseColorFactor=[.79,.80,.81,1], metallicFactor=0, roughnessFactor=.9, doubleSided=True)
step = 0.04
def panels(axis, sign):
    other = 2 if axis == 0 else 0
    us = np.arange(b[0,other], b[1,other] + step, step); vs = np.arange(0.03, H, step)
    U, Vv = np.meshgrid(us, vs); n = U.size
    O = np.zeros((n,3)); O[:,other] = U.ravel(); O[:,1] = Vv.ravel(); O[:,axis] = sign*(abs(b[1,axis]) + 1)
    D = np.zeros((n,3)); D[:,axis] = -sign
    loc, ri, _ = m.ray.intersects_location(O, D, multiple_hits=False)
    depth = np.full(n, np.inf); depth[ri] = np.abs(loc[:,axis] - O[ri,axis]) - 1
    pos = np.full(n, np.nan); pos[ri] = loc[ri.argsort().argsort()*0 + np.arange(len(ri)), axis] if False else np.nan
    pos[ri] = loc[:,axis]
    depth = depth.reshape(U.shape); pos = pos.reshape(U.shape)
    width = abs(b[1,other]-b[0,other])
    hole = depth > 0.35*width        # ray went past this wall (through the opening)
    lab, k = ndimage.label(hole)
    res = []
    for i in range(1, k+1):
        reg = lab == i
        if reg.sum() < 40: continue
        # skip regions touching the top edge (sky above roofline) or outer silhouette
        rows, cols = np.where(reg)
        if rows.max() >= len(vs)-2 or cols.min() == 0 or cols.max() == len(us)-1: continue
        # wall points: ring around region
        ring = ndimage.binary_dilation(reg, iterations=3) & ~reg & np.isfinite(pos) & (depth < 0.35*width)
        A = np.c_[U[ring], Vv[ring], np.ones(ring.sum())]
        coef, *_ = np.linalg.lstsq(A, pos[ring], rcond=None)
        fill = ndimage.binary_dilation(reg, iterations=1)
        res.append((fill, coef, U[reg].mean(), U[reg].min(), U[reg].max()))
    meshes = []
    for fill, coef, um, u0, u1 in res:
        V, F = [], []; idx = {}
        def vid(r, cc):
            if (r,cc) not in idx:
                u, v = us[cc], vs[r]; w = coef @ [u, v, 1] + sign*0.012
                p = [0,0,0]; p[other] = u; p[1] = v; p[axis] = w; idx[(r,cc)] = len(V); V.append(p)
            return idx[(r,cc)]
        R, C = fill.shape
        for r in range(R-1):
            for cc in range(C-1):
                if fill[r,cc] and fill[r+1,cc] and fill[r,cc+1] and fill[r+1,cc+1]:
                    a, bb, c2, d = vid(r,cc), vid(r,cc+1), vid(r+1,cc+1), vid(r+1,cc)
                    F += [[a,bb,c2],[a,c2,d]]
        pm = trimesh.Trimesh(np.array(V), np.array(F), process=True)
        pm.visual = trimesh.visual.TextureVisuals(material=door_mat)
        meshes.append((um, u1-u0, pm))
    return meshes

parts = {'shell': shell, 'door_floor': fl, 'door_sky': sk}
for axis, sign, names in [(2,-1,None),(2,1,None),(0,1,'R'),(0,-1,'L')]:
    ps = panels(axis, sign)
    print('axis', 'XYZ'[axis], sign, [(round(u,2), round(w,2), len(p.faces)) for u, w, p in ps])
    if axis == 2:
        assert len(ps) == 1; parts['door_front' if sign < 0 else 'door_back'] = ps[0][2]
    else:
        ps = sorted(ps, key=lambda t: -len(t[2].faces))[:2]; ps.sort(key=lambda t: t[1])
        assert len(ps) == 2
        parts['door_%sS' % names] = ps[0][2]; parts['door_%sM' % names] = ps[1][2]
sc = trimesh.Scene()
for k, p in parts.items(): sc.add_geometry(p, node_name=k, geom_name=k)
sc.export(out)
print('wrote', out, {k: len(p.faces) for k, p in parts.items()})

# preview: all closed, floor visible
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
fig = plt.figure(figsize=(14,6))
for j, (closed, title) in enumerate([(True,'closed'),(False,'open (doors+floor hidden)')]):
    ax = fig.add_subplot(1,2,j+1, projection='3d')
    for k, p in parts.items():
        if not closed and k.startswith('door_'): continue
        col = '#d0d4d6' if k == 'shell' else '#506070' if k == 'door_floor' else '#e07a3a'
        T = p.triangles[:, :, [0,2,1]]
        if k == 'shell': T = T[::3]
        ax.add_collection3d(Poly3DCollection(T, facecolor=col, edgecolor='none', alpha=1 if k!='shell' else .5))
    ax.set_xlim(-3.25,3.25); ax.set_ylim(-3.25,3.25); ax.set_zlim(0,3); ax.view_init(22,-55); ax.set_title(title)
plt.tight_layout(); plt.savefig(prev, dpi=70)
