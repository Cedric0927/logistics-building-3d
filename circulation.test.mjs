import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import * as THREE from './vendor/three/build/three.module.js';
import {sample,TOTAL} from './simulation.mjs';
import {PERSON_ENTRY,PERSON_EXIT,BOOTH,UNDERBRIDGE_ROAD,BRIDGE_MIN_CLEARANCE,TRUCK_HEIGHT} from './circulation.mjs';

const raw=fs.readFileSync(new URL('./logistics-building.glb',import.meta.url));
const jsonBytes=raw.readUInt32LE(12),binStart=20+jsonBytes+8;
function accessor(index){const a=gltf.accessors[index],v=gltf.bufferViews[a.bufferView],size=a.type==='VEC3'?3:1,bytes={5126:4,5125:4,5123:2,5121:1}[a.componentType],stride=v.byteStride||size*bytes,view=new DataView(raw.buffer,raw.byteOffset+binStart),get={5126:'getFloat32',5125:'getUint32',5123:'getUint16',5121:'getUint8'}[a.componentType],out=[];for(let i=0;i<a.count;i++)for(let j=0;j<size;j++)out.push(view[get]((v.byteOffset||0)+(a.byteOffset||0)+i*stride+j*bytes,true));return out}
const gltf=JSON.parse(raw.toString('utf8',20,20+raw.readUInt32LE(12))),parts=[];
function walk(i,parent=new THREE.Matrix4()){
  const n=gltf.nodes[i],local=new THREE.Matrix4();
  if(n.matrix)local.fromArray(n.matrix);else local.compose(new THREE.Vector3(...(n.translation||[0,0,0])),new THREE.Quaternion(...(n.rotation||[0,0,0,1])),new THREE.Vector3(...(n.scale||[1,1,1])));
  const world=parent.clone().multiply(local);
  if(n.mesh!==undefined){const bounds=new THREE.Box3();for(const p of gltf.meshes[n.mesh].primitives){const a=gltf.accessors[p.attributes.POSITION];bounds.union(new THREE.Box3(new THREE.Vector3(...a.min),new THREE.Vector3(...a.max)).applyMatrix4(world))}const triangles=[];if(/^(Entrance|Stairs|Gate|Security|Roadside|Planting|Garden|Walk|Parking|Welcome|Yard)/.test(n.name))for(const p of gltf.meshes[n.mesh].primitives){const pos=accessor(p.attributes.POSITION),ids=p.indices===undefined?Array.from({length:pos.length/3},(_,i)=>i):accessor(p.indices);for(let k=0;k<ids.length;k+=3)triangles.push(ids.slice(k,k+3).map(i=>new THREE.Vector3(...pos.slice(i*3,i*3+3)).applyMatrix4(world)))}parts.push({name:n.name.replaceAll('_',' '),bounds,triangles})}
  for(const c of n.children||[])walk(c,world);
}
for(const i of gltf.scenes[gltf.scene||0].nodes)walk(i);
const part=name=>{const p=parts.find(p=>p.name===name);assert(p,'Missing baked part: '+name);return p.bounds};
const overlaps=(x0,x1,z0,z1,b)=>x1>b.min.x&&x0<b.max.x&&z1>b.min.z&&z0<b.max.z;

test('booth and stair fronts align; people enter front then use internal left door',()=>{
  const booth=part('Entrance / booth front sidelights'),stair=part('Entrance / stair enclosure front panels');
  assert(Math.abs(booth.max.z-stair.max.z)<.15);
  assert.equal(BOOTH.frontZ,BOOTH.stairFrontZ);
  const front=PERSON_ENTRY.findIndex(p=>p[0]===BOOTH.frontDoor[0]&&p[2]<BOOTH.frontDoor[1]);
  const left=PERSON_ENTRY.findIndex(p=>p[0]<BOOTH.leftDoor[0]&&p[2]===BOOTH.leftDoor[1]);
  assert(front>=0&&left>front);
  // At standing height, actual door leaves, frames and booth walls leave the entry route open.
  const walls=parts.filter(p=>/Entrance \/ (guard booth glazing|booth.*(glazing|base|sidelights|posts)|front door jambs|internal left door jambs|.*open leaf|guard desk)/.test(p.name));
  for(let i=1;i<=left;i++){
    const a=new THREE.Vector3(PERSON_ENTRY[i-1][0],1,PERSON_ENTRY[i-1][2]),b=new THREE.Vector3(PERSON_ENTRY[i][0],1,PERSON_ENTRY[i][2]),dir=b.clone().sub(a),length=dir.length(),ray=new THREE.Ray(a,dir.normalize());
    for(const wall of walls)for(const tri of wall.triangles){const hit=ray.intersectTriangle(...tri,false,new THREE.Vector3());assert(!hit||hit.distanceTo(a)>length-1e-5||hit.distanceTo(a)<1e-5,'Entry path hits '+wall.name)}
  }
});

test('pedestrian ground paths stay outside the vehicle road and descending route uses exit cage',()=>{
  for(const path of [PERSON_ENTRY,PERSON_EXIT])for(let i=1;i<path.length;i++)for(let k=0;k<=20;k++){
    const a=new THREE.Vector3(...path[i-1]),p=a.lerp(new THREE.Vector3(...path[i]),k/20);
    if(p.z>=UNDERBRIDGE_ROAD.minZ&&p.z<=UNDERBRIDGE_ROAD.maxZ)assert(p.y>TRUCK_HEIGHT+.5,'Pedestrian route crosses road at grade');
  }
  const rotor=part('Entrance / one-way exit rotor');
  assert(PERSON_EXIT.some(p=>Math.hypot(p[0]-(rotor.min.x+rotor.max.x)/2,p[2]-(rotor.min.z+rotor.max.z)/2)<.7));
  assert(!PERSON_EXIT.some(p=>p[0]>-34&&p[2]<33.2&&p[2]>29.8));
});

test('truck passes under bridge with real-model height and pillar clearance',()=>{
  const beams=part('Bridge / longitudinal beam flanges'),piers=part('Bridge / concrete support piers');
  assert(Math.abs(beams.min.y-BRIDGE_MIN_CLEARANCE)<.01);
  assert(beams.min.y>TRUCK_HEIGHT+.30,'Insufficient bridge headroom');
  let passedUnder=false;
  for(let t=0;t<=TOTAL;t+=.025){
    const {truck}=sample(t),c=Math.abs(Math.cos(truck.yaw)),s=Math.abs(Math.sin(truck.yaw));
    const hx=c*1.82+s*4.51,hz=s*1.82+c*4.51;
    if(truck.x> -35.2&&truck.x< -30.8&&truck.z<20){passedUnder=true;assert(truck.z-hz>UNDERBRIDGE_ROAD.minZ&&truck.z+hz<UNDERBRIDGE_ROAD.maxZ)}
    // Piers share a batched mesh: test the individual rectangles rather than its enclosing box.
    for(const x of [-34.85,-31.15])for(const z of [10.5,22.8,28.8])assert(!(truck.x+hx>x-.275&&truck.x-hx<x+.275&&truck.z+hz>z-.30&&truck.z-hz<z+.30),'Truck hits bridge pier');
    for(const name of ['Entrance / stair enclosure front panels','Entrance / stair enclosure rear panels','Entrance / guard booth floor','Entrance / turnstile side partition'])assert(!overlaps(truck.x-hx,truck.x+hx,truck.z-hz,truck.z+hz,part(name)),'Truck overlaps '+name);
  }
  assert(passedUnder);assert(piers.min.y<.1);
});

test('left door immediately meets westbound first ascent and eastbound return ascent',()=>{
  const lower=part('Stairs / concrete treads / lower flight');
  assert(Math.abs(lower.max.x-BOOTH.leftDoor[0])<1.3,'First riser is too far from left door');
  assert(lower.min.z<BOOTH.leftDoor[1]&&lower.max.z>BOOTH.leftDoor[1],'First flight is not aligned with the left door');
  function riseDirection(name){const p=parts.find(p=>p.name===name),v=p.triangles.flat(),lo=p.bounds.min.y,hi=p.bounds.max.y;const avg=vs=>vs.reduce((s,p)=>s+p.x,0)/vs.length;return avg(v.filter(p=>Math.abs(p.y-hi)<.001))-avg(v.filter(p=>Math.abs(p.y-lo)<.001))}
  assert(riseDirection('Stairs / concrete treads / lower flight')< -3,'First flight must ascend left/west');
  assert(riseDirection('Stairs / concrete treads / upper flight')>3,'Second flight must ascend back right/east');
});


test('both roadside gates face one road and their vehicle channels cross the actual perimeter unobstructed',()=>{
  const road=part('Roadside / shared external road');
  assert(road.min.z>72 && road.max.z>88,'External road must be in front of the office, not beside it');
  assert(road.min.x< -100 && road.max.x>=59,'Road must run parallel to the full front elevation');
  for(const [gate,cx] of [[1,-137],[2,48]]){
    const crossing=part('Gate'+gate+' / zebra crossing');
    assert(crossing.min.z>road.min.z-6 && crossing.max.z<road.min.z+1);
    assert(cx>road.min.x && cx<road.max.x);
    // Probe across both the old and new fence lines at truck-body height.
    const obstacles=parts.filter(p=>/^(Gate|Security|Roadside|Planting)/.test(p.name));
    for(const offset of (gate===1?[-5.3,-4,-2.7,2.7,4,5.3]:[2.7,4,5.3])){
      const a=new THREE.Vector3(cx+offset,1.5,75),ray=new THREE.Ray(a,new THREE.Vector3(0,0,-1));
      for(const p of obstacles)for(const tri of p.triangles){
        const hit=ray.intersectTriangle(...tri,false,new THREE.Vector3());
        assert(!hit || hit.distanceTo(a)>19,'Gate '+gate+' vehicle channel blocked by '+p.name);
      }
    }
  }
});

test('the entire forecourt meets the loading yard at the same elevation',()=>{
  const yard=part('Site / foundation'),front=part('FrontAccess / continuous forecourt');
  assert(front.min.x<=yard.min.x && front.max.x>=yard.max.x);
  assert(Math.abs(front.min.z-yard.max.z)<.001);
  assert(Math.abs(front.max.y-yard.max.y)<.001);
});

test('bridge sight line clears the yard screen and the signs face both ways',()=>{
  const deck=part('Bridge / structural deck'),panels=part('Bridge / orange safety panels');
  assert(part('Entrance / stair enclosure rear panels').max.y<deck.max.y);
  assert(panels.min.x>deck.max.x-.25);
  for(let i=0;i<12;i++){
    assert(part('Bridge / inside legend '+i).max.x<panels.min.x);
    assert(part('Bridge / outside legend '+i).min.x>panels.max.x);
  }
});

test('ladder marking faces the exit and the fence returns to the booth',()=>{
  const x=b=>(b.min.x+b.max.x)/2;
  assert(Math.abs(x(part('Entrance / pedestrian ladder rungs'))-x(part('Entrance / one-way exit rotor')))<.02);
  assert(Math.abs(part('Entrance / mesh fence posts').min.x-part('Entrance / guard booth floor').max.x)<.15);
});

test('street views flank the two end towers and exit markings bypass the red kiosk',()=>{
  assert(part('Gate1 / rounded kiosk base').max.x<part('West / terminal tower').min.x);
  assert(part('Gate2 / red duty booth').min.x>part('Right / rounded corner tower').max.x);
  assert(part('Gate2 / lane arrow stem').min.x>part('Gate2 / red duty booth').max.x);
  for(const i of [1,2]){
    const letters=part('Gate'+i+' / SF wall lettering'),wall=part('Gate'+i+' / monument wall');
    assert(letters.min.z>wall.max.z && letters.max.z<wall.max.z+.2);
    assert(letters.min.x>=wall.min.x && letters.max.x<=wall.max.x);
  }
});

test('the exit turns left at the perimeter and reaches the right-hand zebra crossing',()=>{
  const route=PERSON_EXIT.slice(PERSON_EXIT.findIndex(p=>p[2]>=34.1));
  const corner=route.findIndex(p=>p[2]>=63);
  assert(corner>0 && route[corner+1][0]>route[corner][0]);
  const [x,,z]=route.at(-1),crossing=part('Gate2 / zebra crossing');
  assert(x>crossing.min.x&&x<crossing.max.x&&z>crossing.min.z&&z<crossing.max.z);
  assert.deepEqual(JSON.parse(fs.readFileSync(new URL('./circulation-layout.json',import.meta.url))).exit,PERSON_EXIT);
  for(let i=1;i<route.length;i++){
    const a=new THREE.Vector3(...route[i-1]),b=new THREE.Vector3(...route[i]);
    const dir=b.clone().sub(a).normalize(),length=a.distanceTo(b);
    for(const h of [.32,1,1.61])for(const offset of [-.27,0,.27]){
      const origin=new THREE.Vector3(a.x+offset*dir.z,h,a.z-offset*dir.x);
      const ray=new THREE.Ray(origin,dir);
      const extent=new THREE.Box3().setFromPoints([origin,ray.at(length,new THREE.Vector3())]);
      const hit=new THREE.Vector3();
      for(const p of parts){
        if(!p.bounds.intersectsBox(extent))continue;
        for(const tri of p.triangles)if(ray.intersectTriangle(...tri,false,hit)){
          assert(hit.distanceTo(origin)>length,'Walk intersects '+p.name+' at '+hit.toArray());
        }
      }
    }
  }
});

test('the welcome lettering faces the right gate and struts are on the dock side',()=>{
  const panel=part('Welcome / perforated panels'),back=part('Welcome / rear braces');
  assert(back.max.z<panel.min.z);
  const letters=parts.filter(p=>p.name.startsWith('Welcome / raised type'));
  assert.equal(letters.length,11);
  for(const {bounds} of letters)assert(bounds.min.z>panel.max.z && bounds.max.z<part('Gate2 / red duty booth').min.z);
});

test('rear hall runs flush to the west tower and retains the east service elevation',()=>{
  const tower=part('West / terminal tower');
  const shell=part('Warehouse / corrugated upper shell');
  const near=(a,b)=>assert(Math.abs(a-b)<.001,`Expected ${a} to align with ${b}`);
  for(const name of ['lower wall base','corrugated upper shell','eave closure']){
    const bounds=part('Warehouse / '+name);
    near(bounds.min.x,tower.min.x);
    near(bounds.max.x,32);
  }
  // The outermost cylindrical seams straddle the wall line by their radius.
  const seams=part('Warehouse / roof standing seams');
  assert(seams.min.x<shell.min.x && seams.min.x>=shell.min.x-.023);
  assert(seams.max.x>shell.max.x && seams.max.x<=shell.max.x+.023);
  near(shell.max.z,tower.min.z);
  near(part('Warehouse / east service canopy').min.x,shell.max.x);
  near(part('Warehouse / west vertical sheet seams').max.x,shell.min.x+.0025);
  near(part('Warehouse / blue plinth').min.x,shell.min.x-.075);
  for(const name of ['low pitch roof','roof edge fascia']){
    const roof=part('Warehouse / '+name);
    near(roof.min.x,shell.min.x-.25);
    near(roof.max.x,shell.max.x+.25);
  }
  const info=JSON.parse(fs.readFileSync(new URL('./building-info.json',import.meta.url)));
  near(info.estimatedDimensionsMeters.rearHallWidth,shell.max.x-shell.min.x);
});
