// node fit.mjs in.glb out.glb <rotYdeg> <axis:w|d|h> <target_cm> [decoded_preview.glb]
// Uniformly scales to metres so the chosen axis equals target, centres X/Z, floor at y=0, front to -Z after rotation.
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS, EXTMeshoptCompression } from '@gltf-transform/extensions';
import { textureCompress, meshopt, dedup, prune, weld, getBounds, flatten, transformMesh } from '@gltf-transform/functions';
import { MeshoptDecoder, MeshoptEncoder } from 'meshoptimizer';

await MeshoptDecoder.ready; await MeshoptEncoder.ready;
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'meshopt.decoder': MeshoptDecoder, 'meshopt.encoder': MeshoptEncoder });
const [inp, out, rot, axis, target, prev] = process.argv.slice(2);
const doc = await io.read(inp);
const scene = doc.getRoot().getDefaultScene() || doc.getRoot().listScenes()[0];
await doc.transform(flatten());
// bake node transforms into meshes
for (const node of doc.getRoot().listNodes()) {
  const m = node.getMesh(); if (!m) continue;
  transformMesh(m, node.getWorldMatrix()); node.setMatrix([1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]);
}
const r = (+rot) * Math.PI / 180, c = Math.cos(r), s = Math.sin(r);
const R = [c,0,-s,0, 0,1,0,0, s,0,c,0, 0,0,0,1];
for (const m of doc.getRoot().listMeshes()) transformMesh(m, R);
let b = getBounds(scene); let ext = [0,1,2].map(i => b.max[i]-b.min[i]);
const idx = {w:0,h:1,d:2}[axis]; const k = (+target/100) / ext[idx];
const cx=(b.max[0]+b.min[0])/2, cz=(b.max[2]+b.min[2])/2, y0=b.min[1];
const T = [k,0,0,0, 0,k,0,0, 0,0,k,0, -cx*k,-y0*k,-cz*k,1];
for (const m of doc.getRoot().listMeshes()) transformMesh(m, T);
b = getBounds(scene); ext = [0,1,2].map(i => +(100*(b.max[i]-b.min[i])).toFixed(1));
console.log(JSON.stringify({w:ext[0],h:ext[1],d:ext[2]}));
for (const n of doc.getRoot().listMaterials()) { if (!process.env.KEEP_NAMES) n.setName('keep_' + (n.getName()||'mat')); n.setDoubleSided(true); }
if (process.env.TEX_JPEG) { const fs = await import('fs'); const t = doc.getRoot().listMaterials().find(m => m.getBaseColorTexture())?.getBaseColorTexture(); if (t) t.setImage(new Uint8Array(fs.readFileSync(process.env.TEX_JPEG))).setMimeType('image/jpeg').setURI('base.jpg'); }
await doc.transform(dedup(), prune());
if (process.env.JPEG_ALL) { const sharp = (await import('sharp')).default; await doc.transform(textureCompress({ encoder: sharp, targetFormat: 'jpeg', quality: 85 })); }
if (prev) { doc.createExtension(EXTMeshoptCompression).dispose(); await io.write(prev, doc); }
await doc.transform(meshopt({ encoder: MeshoptEncoder, level: 'medium' }));
await io.write(out, doc);
