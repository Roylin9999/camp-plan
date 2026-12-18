# car_split.py name radius_m tire_w_m target_hex|none mode   (reads raw/<name>_prev.glb, writes raw/<name>_car.glb)
# Cuts the four wheels out as meshes with material 'tire' (the site hides them and draws spinning wheels in their box),
# recolours the body paint in the texture, names the body material paint_tripo.
import sys, numpy as np, trimesh
from PIL import Image
import matplotlib.colors as mc
name, R, TW, target, mode = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4], sys.argv[5]
m = trimesh.load(f'raw/{name}_prev.glb').to_geometry()
v = m.vertices; b = m.bounds
low = v[v[:,1] < 0.04]
zs = low[:,2]; zf = np.median(zs[zs < 0]); zb = np.median(zs[zs > 0])
print('contact z front/back', zf.round(3), zb.round(3), 'wheelbase', (zb-zf).round(3))
c = m.triangles_center
parts = {}; wheel = np.zeros(len(c), bool)
for zn, z0 in [('F', zf), ('B', zb)]:
    for sn, s in [('L', -1), ('R', 1)]:
        side = c[:,0]*s > 0
        xo = (v[:,0]*s)[(np.abs(v[:,2]-z0) < R) & (v[:,1] < 2*R)].max()
        d = np.hypot(c[:,1]-R, c[:,2]-z0)
        sel = side & (d < R*1.0) & (c[:,0]*s > xo - TW)
        wheel |= sel; parts[f'tire_{zn}{sn}'] = sel
        print(zn, sn, 'outer x', xo.round(3), 'faces', sel.sum())
mat = m.visual.material
img = mat.baseColorTexture.convert('RGB') if mat.baseColorTexture is not None else None
if img is not None and target != 'none':
    a = np.asarray(img).astype(float)/255; hsv = mc.rgb_to_hsv(a); h, s, val = hsv[...,0], hsv[...,1], hsv[...,2]
    th = mc.rgb_to_hsv(np.array([int(target[i:i+2],16) for i in (0,2,4)], float)/255)
    if mode == 'hue':      # shift coloured paint (blue/green) to target
        msk = (s > 0.10) & (val > 0.12) & (((h > 0.45) & (h < 0.75)) | ((h > 0.12) & (h < 0.45)))
    else:                  # 'all': everything that is not near black
        msk = val > 0.22
    vv = val[msk]; hsv[...,0][msk] = th[0]; hsv[...,1][msk] = th[1]
    hsv[...,2][msk] = np.clip(vv * th[2] / np.percentile(vv, 60), 0, 1)
    img = Image.fromarray((mc.hsv_to_rgb(hsv)*255).astype('uint8')); print('recoloured', msk.mean().round(3))
def piece(mask, matname):
    p = m.submesh([np.where(mask)[0]], append=True)
    mt = p.visual.material.copy(); mt.name = matname; mt.doubleSided = True
    if img is not None and matname.startswith('paint'): mt.baseColorTexture = img
    if matname == 'tire': mt.baseColorTexture = None
    mt.metallicRoughnessTexture = None; mt.normalTexture = None   # site sets paint roughness/metalness itself
    p.visual.material = mt; return p
sc = trimesh.Scene(); sc.add_geometry(piece(~wheel, 'paint_tripo'), node_name='body', geom_name='body')
for k, msk in parts.items(): sc.add_geometry(piece(msk & True, 'tire'), node_name=k, geom_name=k)
sc.export(f'raw/{name}_car.glb')
if img is not None: img.save(f'raw/{name}_tex.jpg', quality=88)
