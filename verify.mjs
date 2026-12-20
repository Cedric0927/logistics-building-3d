import assert from 'node:assert/strict';
import {readFile,writeFile,readdir} from 'node:fs/promises';
import {createHash} from 'node:crypto';

const files=['index.html','building.html','app.mjs','simulation.mjs','simulation.test.mjs','simulation.css','serve.mjs','package.json','logistics-building.glb','logistics-building.blend','reference.jpg','building-preview.png','building-info.json','create-building.py','facade-tiles.png','glass-reflection.png','vendor/model-viewer.min.js','vendor/LICENSE-model-viewer'];
const root=new URL('.',import.meta.url);
files.push('oss-models.mjs','oss/manifest.json');
files.push('perforated.png','winter-grass.png','asphalt.png','concrete.png','reference-gate-1.jpg','reference-gate-2.jpg','gates-preview.png','circulation.mjs','circulation.test.mjs','circulation-layout.json','circulation-preview.png','entrance-preview.png','reference-front-entrance.jpg','warehouse-preview.png','reference-ground-bridge.jpg','reference-right-warehouse.jpg','bridge-preview.png','reference-right-bridge.jpg','reference-left-bridge.jpg','bridge-pavers.png','preview.html','embed-example.html','lighting.mjs','light-cycle.mjs','lighting.test.mjs','create-equipment.py','refined-equipment.blend','refined-equipment.glb','equipment-preview.png','equipment-info.json');
async function collect(dir){for(const entry of await readdir(new URL(dir,root),{withFileTypes:true})){const name=dir+'/'+entry.name;if(entry.isDirectory())await collect(name);else files.push(name)}}
await collect('vendor/three');
const hashes={};
for(const file of files){
  const data=await readFile(new URL(file,root));
  assert(data.length>0,`Empty file: ${file}`);
  hashes[file]=createHash('sha256').update(data).digest('hex');
}
if(process.argv.includes('--update')){
  await writeFile(new URL('asset-manifest.json',root),JSON.stringify(hashes,null,2)+'\n');
  console.log('Asset manifest updated.');
}
const expected=JSON.parse(await readFile(new URL('asset-manifest.json',root),'utf8'));
assert.deepEqual(hashes,expected,'Asset hashes differ from the published version.');
const glb=await readFile(new URL('logistics-building.glb',root));
assert.equal(glb.toString('ascii',0,4),'glTF');
assert.equal(glb.readUInt32LE(4),2);
assert.equal(glb.readUInt32LE(8),glb.length);
const json=JSON.parse(glb.toString('utf8',20,20+glb.readUInt32LE(12)));
assert(json.meshes.length>0,'No meshes found');
for(const part of ['Walk / pickets','Parking / steel columns','Garden / planting bed','Welcome / perforated panels','Welcome / rear braces','Gate1 / rounded kiosk base','Gate2 / red duty booth','Roadside / shared external road','Gate1 / zebra crossing','Gate2 / large SF entrance wall','LeftWing / upper storeys','Center / rounded entrance tower','Center / entry door glazing','Bridge / structural deck','Stairs / concrete treads','Stairs / return landing','RightSide / grouped office windows / glazing','Warehouse / corrugated upper shell','Warehouse / east clerestory glazing','Security / coiled top wire','Entrance / guard booth glazing east','Entrance / west parking canopy / roof','Entrance / pedestrian ladder rungs','Entrance / open gate frame','Entrance / internal left door open leaf','Entrance / one-way exit rotor','Entrance / one-way turnstile cage'])assert(json.nodes.some(n=>n.name.replaceAll('_',' ').includes(part)), 'Missing campus component: '+part);

assert(json.images.length>0,'No textures found');
for(const image of json.images)assert(Number.isInteger(image.bufferView)&&!image.uri,'Texture must be embedded');
for(const buffer of json.buffers)assert(!buffer.uri,'Buffer must be embedded');
const equipment=await readFile(new URL('refined-equipment.glb',root));
assert.equal(equipment.toString('ascii',0,4),'glTF');
assert.equal(equipment.readUInt32LE(4),2);
assert.equal(equipment.readUInt32LE(8),equipment.length);
const equipmentJson=JSON.parse(equipment.toString('utf8',20,20+equipment.readUInt32LE(12)));
const pivots=['TruckAsset','ConveyorAsset','CargoLeft','CargoRight','CargoRoof','CargoFront','DoorLeft','DoorRight','Wheel_FL','Wheel_FR','Wheel_RL','Wheel_RR','BeltSection1','BeltSection2','BeltSection3'];
for(const name of pivots)assert.equal(equipmentJson.nodes.filter(n=>n.name===name).length,1,`Missing or ambiguous animation pivot: ${name}`);
for(const buffer of equipmentJson.buffers)assert(!buffer.uri,'Equipment must be self-contained');
console.log(`Refined equipment: ${equipmentJson.meshes.length} meshes; ${pivots.length} animation pivots verified.`);
const html=await readFile(new URL('index.html',root),'utf8');
for(const match of html.matchAll(/(?:src|href)="(\.\/[^"#]+)"/g))await readFile(new URL(match[1],root));
for(const match of html.matchAll(/<script type="module">([\s\S]*?)<\/script>/g))new Function(match[1]);
assert(!/\bsrc="https?:\/\//i.test(html),'Runtime dependencies must be local');
console.log(`Verified ${files.length} assets; GLB ${glb.length} bytes, ${json.meshes.length} meshes, ${json.images.length} embedded textures.`);
