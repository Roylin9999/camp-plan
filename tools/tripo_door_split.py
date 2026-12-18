# gigi_split.py in_prev.glb out.glb halfwidth_m top_m : cut the front door triangle out of the shell into node door_front
import sys, numpy as np, trimesh
src, out, hw, top = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
m = trimesh.load(src).to_geometry()
c, n = m.triangles_center, m.face_normals
zmin = m.bounds[0,2]
# triangular door: width hw at the ground, tapering to 0 at y=top
lim = hw * np.clip(1 - c[:,1]/top, 0, 1)
door = (np.abs(c[:,0]) < lim) & (c[:,2] < zmin*0.25) & (n[:,2] < -0.2) & (c[:,1] > 0.02)
print('door faces', door.sum(), 'of', len(c))
d = m.submesh([np.where(door)[0]], append=True); s = m.submesh([np.where(~door)[0]], append=True)
for g,name in [(d,'keep_door'),(s,'keep_shell')]:
    mt = g.visual.material.copy(); mt.name = name; mt.doubleSided = True; g.visual.material = mt
sc = trimesh.Scene(); sc.add_geometry(s, node_name='shell', geom_name='shell'); sc.add_geometry(d, node_name='door_front', geom_name='door_front')
sc.export(out)
print('door bounds', d.bounds.round(2).tolist())
