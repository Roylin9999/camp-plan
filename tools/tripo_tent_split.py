# tent_split.py in_prev.glb out.glb 'JSON door specs'
# Each spec: {"name":"door_front","n":[0,0,-1],"x":[x0,x1],"y":[y0,y1],"z":[z0,z1],"tri":0}
#  faces whose normal·n > 0.35 and whose centre lies in the box go into that door node; tri=1 tapers the x range to 0 at y1.
import sys, os, json, numpy as np, trimesh
src, out, specs = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
m = trimesh.load(src).to_geometry(); c, n = m.triangles_center, m.face_normals
b = m.bounds; print('bounds', b.round(2).tolist())
used = np.zeros(len(c), bool); parts = {}
for s in [s for s in specs if 'fill' not in s]:
    x0, x1 = s.get('x', [-99, 99]); y0, y1 = s.get('y', [-99, 99]); z0, z1 = s.get('z', [-99, 99])
    dd = n @ np.array(s['n'], float); dd = np.abs(dd) if s.get('abs') else dd
    sel = (dd > s.get('dot', 0.35)) & (c[:,1] > y0) & (c[:,1] < y1) & (c[:,2] > z0) & (c[:,2] < z1) & ~used
    if s.get('tri'):
        cx = (x0 + x1) / 2; hw = (x1 - x0) / 2 * np.clip((y1 - c[:,1]) / (y1 - y0), 0, 1)
        sel &= np.abs(c[:,0] - cx) < hw
    else: sel &= (c[:,0] > x0) & (c[:,0] < x1)
    used |= sel; parts[s['name']] = sel; print(s['name'], sel.sum())
# fill specs: {"fill":"door_front","axis":2,"sign":-1,"depth":0.6,"color":[r,g,b,a],"off":0.02,"ymin":0.03}
from scipy import ndimage
def fill_panel(f):
    ax, sg = f['axis'], f['sign']; ot = 2 if ax == 0 else 0; st = 0.03
    us = np.arange(b[0,ot], b[1,ot]+st, st); vs = np.arange(f.get('ymin',0.03), b[1,1], st); U, V = np.meshgrid(us, vs)
    O = np.zeros((U.size,3)); O[:,ot] = U.ravel(); O[:,1] = V.ravel(); O[:,ax] = sg*(abs(b[1 if sg>0 else 0, ax]) + 1)
    D = np.zeros((U.size,3)); D[:,ax] = -sg
    loc, ri, ti = mf.ray.intersects_location(O, D, multiple_hits=False)
    roof = np.zeros(U.size, bool); roof[ri] = (np.abs(mf.face_normals[ti,1]) > f.get('roofny', 0.6)) & (loc[:,1] > f.get('roofy', 0.8))
    dep = np.full(U.size, np.inf); dep[ri] = np.abs(loc[:,ax] - O[ri,ax]) - 1; pos = np.full(U.size, np.nan); pos[ri] = loc[:,ax]
    dep = dep.reshape(U.shape); pos = pos.reshape(U.shape)
    R2 = roof.reshape(U.shape); hole = (~np.isfinite(dep) | (dep > f.get('depth',0.6))) & ~R2
    under = np.zeros_like(hole)
    for cc in range(hole.shape[1]):
        rr = np.where(R2[:,cc])[0]
        if len(rr): under[:rr.min(), cc] = True
    hole &= under
    if os.environ.get('DBG'):
        from PIL import Image; im = np.zeros(hole.shape+(3,),np.uint8); im[...,0]=R2*255; im[...,1]=hole*255; im[...,2]=np.isfinite(dep)*120; Image.fromarray(np.flipud(im)).resize((hole.shape[1]*3,hole.shape[0]*3)).save(f"raw/dbg_{f['fill']}.png")
    lab, k = ndimage.label(hole); sizes = ndimage.sum(hole, lab, range(1,k+1))
    keep = [i+1 for i in range(k) if sizes[i] > f.get('minpix', 60)]
    out = []
    for i in keep:
        reg = lab == i; ring = ndimage.binary_dilation(reg, iterations=3) & ~reg & np.isfinite(pos)
        plane = (np.nanpercentile(pos[ring], 90 if sg>0 else 10) if f.get('outer') else np.nanpercentile(pos[ring], 50)) if ring.any() else b[0 if sg<0 else 1, ax]
        if f.get('down', 1): reg = np.flip(np.maximum.accumulate(np.flip(reg, 0), axis=0), 0)
        reg = ndimage.binary_dilation(reg, iterations=1)
        Vt, F, idx = [], [], {}
        def vid(r, cc):
            if (r,cc) not in idx:
                p = [0,0,0]; p[ot] = us[cc]; p[1] = vs[r]; p[ax] = plane + sg*f.get('off',0.02); idx[(r,cc)] = len(Vt); Vt.append(p)
            return idx[(r,cc)]
        R, C = reg.shape
        for r in range(R-1):
            for cc in range(C-1):
                if reg[r,cc] and reg[r+1,cc] and reg[r,cc+1] and reg[r+1,cc+1]:
                    a, bb, c2, d = vid(r,cc), vid(r,cc+1), vid(r+1,cc+1), vid(r+1,cc); F += [[a,bb,c2],[a,c2,d]]
        if F: out.append((reg.sum(), np.mean(U[reg]), trimesh.Trimesh(np.array(Vt), np.array(F))))
    return out
from trimesh.visual.material import PBRMaterial
fills = {}
mf = m.submesh([np.where(~used)[0]], append=True) if used.any() else m
for f in [s for s in specs if 'fill' in s]:
    ps = fill_panel(f); print(f['fill'], [(int(a), round(u,2)) for a,u,_ in ps])
    if not ps: continue
    pick = f.get('pick', 'largest')
    ps.sort(key=lambda t: -t[0]); sel = ps[:1] if pick == 'largest' else ps
    pm = trimesh.util.concatenate([t[2] for t in sel])
    pm.visual = trimesh.visual.TextureVisuals(material=PBRMaterial(name='keep_'+f['fill'], baseColorFactor=f.get('color',[40,40,40,255]), metallicFactor=0, roughnessFactor=.9, doubleSided=True, alphaMode=('BLEND' if f.get('color',[0,0,0,255])[3] < 255 else None)))
    fills[f['fill']] = pm
def piece(mask, nm):
    p = m.submesh([np.where(mask)[0]], append=True); mt = p.visual.material.copy(); mt.name = 'keep_' + nm; mt.doubleSided = True; p.visual.material = mt; return p
sc = trimesh.Scene(); sc.add_geometry(piece(~used, 'shell'), node_name='shell', geom_name='shell')
for k, msk in parts.items():
    if msk.any(): sc.add_geometry(piece(msk, k), node_name=k, geom_name=k)
for k, pm in fills.items(): sc.add_geometry(pm, node_name=k, geom_name=k)
sc.export(out)
