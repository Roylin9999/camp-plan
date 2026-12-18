// node stand.mjs in_decoded.glb out.glb <stand_height_cm> <spread_cm> [preview.glb]
// Lifts the (already fitted) model onto a procedural tripod light stand.
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS, EXTMeshoptCompression } from '@gltf-transform/extensions';
import { meshopt, getBounds, transformMesh, dedup, prune } from '@gltf-transform/functions';
import { MeshoptDecoder, MeshoptEncoder } from 'meshoptimizer';
await MeshoptDecoder.ready; await MeshoptEncoder.ready;
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'meshopt.decoder': MeshoptDecoder, 'meshopt.encoder': MeshoptEncoder });
const [inp, out, hcm, spcm, prev] = process.argv.slice(2);
const H = +hcm/100, S = +spcm/200;
const doc = await io.read(inp);
const scene = doc.getRoot().listScenes()[0];
for (const m of doc.getRoot().listMeshes()) transformMesh(m, [1,0,0,0,0,1,0,0,0,0,1,0,0,H,0,1]);
const buf = doc.getRoot().listBuffers()[0];
const pos = [], nor = [], ind = [];
function cyl(a, b, r, seg = 10) {
  const d = b.map((v,i)=>v-a[i]); const L = Math.hypot(...d); const u = d.map(v=>v/L);
  let t = Math.abs(u[1]) < 0.9 ? [0,1,0] : [1,0,0];
  const cr = (p,q)=>[p[1]*q[2]-p[2]*q[1], p[2]*q[0]-p[0]*q[2], p[0]*q[1]-p[1]*q[0]];
  let x = cr(u,t); const xl = Math.hypot(...x); x = x.map(v=>v/xl); const y = cr(u,x);
  const base = pos.length/3;
  for (let i=0;i<=seg;i++){ const an=2*Math.PI*i/seg, cs=Math.cos(an), sn=Math.sin(an);
    const n=[0,1,2].map(k=>x[k]*cs+y[k]*sn);
    for (const e of [a,b]) { pos.push(...[0,1,2].map(k=>e[k]+n[k]*r)); nor.push(...n); } }
  for (let i=0;i<seg;i++){ const p=base+2*i; ind.push(p,p+2,p+1, p+1,p+2,p+3); }
}
const hub = 0.22;
cyl([0,hub-0.02,0],[0,H-0.01,0],0.012);            // centre pole
cyl([0,H-0.012,0],[0,H,0],0.05,16);                 // mount plate
for (let i=0;i<3;i++){ const an = Math.PI/2 + i*2*Math.PI/3;   // legs (one at back)
  const f=[Math.cos(an)*S,0,Math.sin(an)*S];
  cyl([0,hub,0], f, 0.009); cyl([f[0]*0.5,hub*0.5,f[2]*0.5],[0,hub-0.1,0],0.005); }
const acc = (arr, type, T) => doc.createAccessor().setArray(new T(arr)).setType(type).setBuffer(buf);
const prim = doc.createPrimitive().setAttribute('POSITION', acc(pos,'VEC3',Float32Array)).setAttribute('NORMAL', acc(nor,'VEC3',Float32Array)).setIndices(acc(ind,'SCALAR',Uint32Array))
  .setMaterial(doc.createMaterial('keep_stand').setBaseColorFactor([0.12,0.12,0.13,1]).setMetallicFactor(0.6).setRoughnessFactor(0.45).setDoubleSided(true));
scene.addChild(doc.createNode('stand').setMesh(doc.createMesh('stand').addPrimitive(prim)));
const b = getBounds(scene); console.log(JSON.stringify([0,1,2].map(i=>+(100*(b.max[i]-b.min[i])).toFixed(1))));
await doc.transform(dedup(), prune());
if (prev) { doc.createExtension(EXTMeshoptCompression).dispose(); await io.write(prev, doc); }
await doc.transform(meshopt({ encoder: MeshoptEncoder, level: 'medium' }));
await io.write(out, doc);
