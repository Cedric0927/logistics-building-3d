import {PERSON_ENTRY,PERSON_EXIT,VEHICLE_APPROACH} from './circulation.mjs';
import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {createLighting} from './lighting.mjs';
import {formatHour} from './light-cycle.mjs';
import {sample,nextPhase,TOTAL,DOCK_X,CARGO_COUNT} from './simulation.mjs';

const params=new URLSearchParams(location.search),embedded=params.get('embed')==='1';
const optionNumber=(name,fallback,min,max)=>{const value=params.get(name);const n=value===null?NaN:Number(value);return Number.isFinite(n)?Math.min(max,Math.max(min,n)):fallback};
const $=s=>document.querySelector(s),container=$('#scene');
let renderer,ready=false,playing=false,time=0,last=performance.now(),speed=1,lastTitle='';
const scene=new THREE.Scene();
const camera=new THREE.PerspectiveCamera(40,1,.1,700);
let controls,dockLabel,lighting,circulationOverlay;
const entranceCutawayParts=[],routeStrokes=[],routeLabels=[];
let lightHour=12,targetHour=12;
const truck=new THREE.Group(),conveyor=new THREE.Group();
const wheels=[],parcels=[],cutawayParts=[],beltSections=[],beltTreads=[];
const mats={};
const material=(color,opts={})=>new THREE.MeshStandardMaterial({color,roughness:.65,...opts});
mats.white=material('#eef0e8');mats.dark=material('#263a3b');mats.glass=material('#254655',{metalness:.35,roughness:.25});
mats.green=material('#28664b');mats.yellow=material('#e7a938');mats.rubber=material('#24292a');mats.steel=material('#b7c4bf',{metalness:.55,roughness:.38});
mats.wood=material('#aa8250');mats.box=material('#c9a878');mats.tape=material('#e5cb9e');mats.orange=material('#d68d32');
function box(parent,size,pos,mat){const m=new THREE.Mesh(new THREE.BoxGeometry(...size),mat);m.position.set(...pos);m.castShadow=true;m.receiveShadow=true;parent.add(m);return m}
function labelTexture(body,bg='#eff2e8',color='#28553e'){
  const canvas=document.createElement('canvas');canvas.width=1024;canvas.height=256;
  const ctx=canvas.getContext('2d');ctx.fillStyle=bg;ctx.fillRect(0,0,1024,256);ctx.font='bold 78px "Microsoft YaHei", sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle=color;ctx.fillText(body,512,130);
  const t=new THREE.CanvasTexture(canvas);t.colorSpace=THREE.SRGBColorSpace;return t;
}
function label(body,pos,width=5,color='#28553e'){
  const sprite=new THREE.Sprite(new THREE.SpriteMaterial({map:labelTexture(body, '#eff2e8',color),depthTest:false}));sprite.position.set(...pos);sprite.scale.set(width,width/4,1);sprite.renderOrder=5;scene.add(sprite);return sprite;
}

function makeCirculationOverlay(){
  circulationOverlay=new THREE.Group();circulationOverlay.name='Development circulation overlay';scene.add(circulationOverlay);
  function route(points,color){const material=new THREE.MeshBasicMaterial({color,transparent:true,opacity:.85,depthTest:false});for(let i=1;i<points.length;i++){
    const a=new THREE.Vector3(...points[i-1]),b=new THREE.Vector3(...points[i]),d=b.clone().sub(a),m=new THREE.Mesh(new THREE.CylinderGeometry(.055,.055,d.length(),7),material);m.position.copy(a).add(b).multiplyScalar(.5);m.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),d.normalize());m.renderOrder=20;routeStrokes.push(m);circulationOverlay.add(m);
  }}
  route(PERSON_ENTRY,0x22a96b);route(PERSON_EXIT.map(([x,y,z])=>[x-.12,y+.04,z]),0xe68b25);route(VEHICLE_APPROACH.map(([x,z])=>[x,.16,z]),0x208ed0);
  for(const [title,pos,width,color] of [
    ['进：正门→左门→楼梯',[-29.5,4.4,35],6,'#24754c'],
    ['出：下楼→单向门',[-40.5,3.8,35],5.5,'#a85e1f'],
    ['沿围墙左转',[-27,3,64],8,'#a85e1f'],
    ['右侧门',[48,5,67],8,'#a85e1f'],
    ['车：桥下通行',[-32,2.2,15],6,'#246b96']
  ]){
    const sprite=label(title,pos,width,color);
    routeLabels.push({sprite,width});circulationOverlay.add(sprite);
  }
  for(const [a,b,color] of [[[-17,.3,64],[-11,.3,64],0xe68b25],[[26,.3,64],[29,.3,64],0xe68b25],[[47.8,.3,66],[47.8,.3,70],0xe68b25],[[-34.2,.3,30.65],[-37,1.3,30.65],0x22a96b],[[-35.47,.3,34],[-35.47,.3,37],0xe68b25],[[-35,.3,16.2],[-30,.3,16.2],0x208ed0]]){
    const start=new THREE.Vector3(...a),direction=new THREE.Vector3(...b).sub(start),arrow=new THREE.ArrowHelper(direction.clone().normalize(),start,direction.length(),color,.55,.3);circulationOverlay.add(arrow);
  }
  circulationOverlay.visible=false;
}

async function loadEquipment(){
  const equipment=await new GLTFLoader().loadAsync('./refined-equipment.glb');
  const find=name=>{const o=equipment.scene.getObjectByName(name);if(!o)throw new Error('Missing equipment pivot: '+name);return o};
  truck.add(find('TruckAsset'));conveyor.add(find('ConveyorAsset'));scene.add(truck,conveyor);conveyor.position.x=DOCK_X;
  for(const name of ['Wheel_FL','Wheel_FR','Wheel_RL','Wheel_RR'])wheels.push(truck.getObjectByName(name));
  for(const name of ['CargoLeft','CargoRight','CargoRoof','CargoFront'])cutawayParts.push(truck.getObjectByName(name));
  for(let i=1;i<=3;i++)beltSections.push(conveyor.getObjectByName('BeltSection'+i));
  for(let i=0;i<65;i++)beltTreads.push(box(conveyor,[.99,.014,.045],[0,1.405,0],mats.dark));
  for(const root of [truck,conveyor])root.traverse(o=>{if(o.isMesh){o.castShadow=true;o.receiveShadow=true}});
  // Reuse the detailed asset; each parked truck has independent door/wheel transforms.
  for(const [i,x] of [-15,-8.2,-84.5,19].entries()){
    const parked=truck.getObjectByName('TruckAsset').clone(true);
    parked.name='ParkedSFTruck'+(i+1);parked.position.set(x,.01,12.2);scene.add(parked);
  }
  lighting.bindTruck(truck);
  for(const o of scene.children)if(o.name.startsWith('ParkedSFTruck'))lighting.bindTruck(o);
  lighting.bindConveyor(conveyor);
  return [truck.getObjectByName('DoorLeft'),truck.getObjectByName('DoorRight')];
}
function makeParcel(i){
  const p=new THREE.Group();p.name='Carton '+(i+1);scene.add(p);
  box(p,[.60,.57,.59],[0,.285,0],i%3===0?mats.box:mats.wood);
  box(p,[.085,.012,.60],[0,.577,0],mats.tape);
  box(p,[.085,.57,.012],[0,.285,.30],mats.tape);
  box(p,[.22,.13,.014],[-.16,.35,.307],mats.white);
  return p;
}
const dockGuides=[];
function zone(x,z,w,d,color){
  const m=box(scene,[w,.035,d],[x,.025,z],new THREE.MeshStandardMaterial({color,transparent:true,opacity:.16,depthWrite:false}));m.receiveShadow=false;
  const pts=[[-w/2,-d/2],[w/2,-d/2],[w/2,d/2],[-w/2,d/2],[-w/2,-d/2]].map(([a,b])=>new THREE.Vector3(x+a,.065,z+b));
  const line=new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),new THREE.LineDashedMaterial({color,dashSize:.45,gapSize:.25}));line.computeLineDistances();scene.add(line);dockGuides.push(m,line);
}
const photoViews={
  photo1:{pos:[-32.4,7.05,28.5],target:[-23,7.85,8],lens:17,image:'./reference-right-bridge.jpg'},
  photo2:{pos:[-34.45,7.05,28.8],target:[-45,7.32,8],lens:16,image:'./reference-left-bridge.jpg'},
  photo3:{pos:[-35.25,1.62,54],target:[-35.33,3.55,33],lens:20,image:'./reference-front-entrance.jpg'},
  photo4:{pos:[45,1.65,28.5],target:[-15,5.25,7],lens:17,image:'./reference-ground-bridge.jpg'},
  photo5:{pos:[57,1.65,15],target:[34,8.3,-10],lens:22,image:'./reference-right-warehouse.jpg'},
  photo6:{pos:[-136.45,1.65,84],target:[-137.1,2.32,66],lens:19.5,image:'./reference-gate-1.jpg'},
  photo7:{pos:[54,1.65,87],target:[47.7,1.15,66],lens:23,image:'./reference-gate-2.jpg'},
  photo8:{pos:[-8.8,1.6,63.45],target:[12,3.15,8],lens:16,localOnly:true,image:'./reference-garden.jpg'},
  photo9:{pos:[32.45,1.63,62.94],target:[-9,3.75,23],lens:14,localOnly:true,image:'./reference-perimeter.jpg'},
  photo10:{pos:[32.28,1.6,61.46],target:[37.28,-.77,31],lens:64,localOnly:true,image:'./reference-welcome.jpg'}
};
const photoSelect=$('#photo-view'),photoToggle=$('#photo-toggle'),reference=$('#reference');
let currentView='overview';
// Distance follows the same surveyed-by-eye polyline as the orange exit overlay.
// Keep the feet on the path, easing the gaze through turns and toward landmarks.
const walkPoints=PERSON_EXIT.slice(PERSON_EXIT.findIndex(p=>p[2]>=34.1)).map(([x,,z])=>new THREE.Vector3(x,1.61,z));
const walkPath=new THREE.CurvePath();
for(let i=1;i<walkPoints.length;i++)walkPath.add(new THREE.LineCurve3(walkPoints[i-1],walkPoints[i]));
const walkLength=walkPath.getLength(),walkSlider=$('#walk-distance');
let distance=0,walking=false;
walkSlider.max=walkLength;
const pointAt=d=>walkPath.getPoint(THREE.MathUtils.clamp(d/walkLength,0,1));
function walkCamera(){
  const eye=pointAt(distance);
  const forward=pointAt(distance+3).sub(pointAt(distance-3)).normalize();
  const gaze=(x,z,amount)=>{
    const delta=new THREE.Vector3(x,eye.y,z).sub(eye).normalize();
    forward.lerp(delta,amount).normalize();
  };
  const glance=(center,width)=>Math.max(0,Math.cos(Math.PI*Math.min(1,Math.abs(distance-center)/width)/2))**2;
  const garden=glance(56,15),wall=glance(103,8);
  gaze(9,7,garden);
  gaze(37,31,wall);
  forward.y=.046*garden+.012*wall-.024-.32*THREE.MathUtils.smoothstep(eye.z,66,71);
  camera.position.copy(eye);
  controls.target.copy(eye).addScaledVector(forward,6);
  camera.lookAt(controls.target);
  walkSlider.value=distance;
  $('#walk-play').textContent=walking?'暂停步行':distance>=walkLength?'重新步行':'继续步行';
  $('#walk-section').textContent=distance>=walkLength?'到达右侧门':eye.z>66?'走向斑马线':eye.x>44?'右侧门':eye.x>33?'回望欢迎墙':eye.x>5?'露天车位':eye.x>-22?'路过绿地':distance>26?'沿围墙左转':'转闸外直行';
}
$('#walk-play').addEventListener('click',()=>{
  if(distance>=walkLength)distance=0;
  walking=!walking;
  walkCamera();
});
walkSlider.addEventListener('input',()=>{
  distance=walkSlider.valueAsNumber;
  if(walkLength-distance<.005)distance=walkLength;
  walking=false;
  walkCamera();
});
function projection(){
  const photo=photoViews[currentView];
  if(photo){
    const ratio=['photo3','photo10'].includes(currentView)?3/4:4/3;
    const halfHeight=18/photo.lens/Math.max(1,ratio);
    camera.fov=THREE.MathUtils.radToDeg(2*Math.atan(halfHeight*Math.max(1,ratio/camera.aspect)));
  }else{
    camera.fov=currentView==='walk'?68:40;
  }
  camera.updateProjectionMatrix();
}
function showReference(show){
  reference.hidden=!show;
  photoToggle.textContent=show?'返回模型':'查看原图';
  photoToggle.setAttribute('aria-pressed',String(show));
}
photoSelect.addEventListener('change',()=>setView(photoSelect.value||'overview'));
photoToggle.addEventListener('click',()=>showReference(reference.hidden));
reference.addEventListener('click',()=>showReference(false));
function setupScene(){
  renderer=new THREE.WebGLRenderer({antialias:true,alpha:true});renderer.setPixelRatio(Math.min(devicePixelRatio,1.7));renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFShadowMap;renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=1.05;container.appendChild(renderer.domElement);renderer.domElement.setAttribute('aria-label','三维物流场院：货车、伸缩传送带与入线纸箱');
  controls=new OrbitControls(camera,renderer.domElement);controls.enableDamping=true;controls.maxPolarAngle=Math.PI/2-.025;controls.minDistance=12;controls.maxDistance=640;
  lighting=createLighting(scene,renderer,$('#stage'));
  const pmrem=new THREE.PMREMGenerator(renderer),room=new RoomEnvironment();scene.environment=pmrem.fromScene(room,.04).texture;scene.environmentIntensity=.65;room.dispose();pmrem.dispose();
  const ground=new THREE.Mesh(new THREE.PlaneGeometry(500,500),new THREE.ShadowMaterial({opacity:.14}));ground.rotation.x=-Math.PI/2;ground.position.y=-.45;ground.receiveShadow=true;scene.add(ground);
  zone(DOCK_X,13,4.2,10,'#3b8b65');
  dockLabel=label('07 号月台 · 直送分拨线',[DOCK_X,5.3,7.5],5.1);
  setView('overview');new ResizeObserver(resize).observe(container);resize();
}
function resize(){
  if(!renderer)return;
  const w=container.clientWidth,h=container.clientHeight;
  renderer.setSize(w,h,false);
  camera.aspect=w/Math.max(1,h);
  projection();
}
function setView(view){
  if(!controls)return;
  currentView=view;
  const isMap=view==='exit'||view==='top';
  const stroke=isMap?3.2:1;
  for(const mesh of routeStrokes)mesh.scale.set(stroke,1,stroke);
  for(const {sprite,width} of routeLabels){
    const size=width*(isMap?1.9:1);
    sprite.scale.set(size,size/4,1);
  }
  const onFoot=view==='walk';
  $('#walk-controls').hidden=!onFoot||embedded;
  $('#stage').classList.toggle('walking',onFoot);
  controls.enabled=!onFoot&&(!embedded||params.get('interactive')!=='0');
  walking=onFoot&&(!embedded||params.get('autoplay')!=='0');
  if(onFoot){
    distance=embedded?optionNumber('distance',0,0,walkLength):0;
    $('#entry-cutaway').checked=false;
  }
  const photo=photoViews[view];
  controls.maxPolarAngle=photo?Math.PI*.67:['ground','approach'].includes(view)?Math.PI/2+.08:Math.PI/2-.025;
  controls.minDistance=photo?1:12;
  photoSelect.value=photo?view:'';
  const hasReference=photo && (!photo.localOnly || ['127.0.0.1','localhost','[::1]',''].includes(location.hostname));
  photoToggle.hidden=!hasReference || !!photo?.localOnly;
  showReference(false);
  if(photo){
    reference.onload=()=>{if(view===currentView)photoToggle.hidden=false};
    reference.onerror=()=>{photoToggle.hidden=true;showReference(false)};
    if(hasReference)reference.src=photo.image;
    else reference.removeAttribute('src');
    $('#entry-cutaway').checked=false;
  }
  for(const guide of dockGuides)guide.visible=!photo&&!onFoot;
  projection();
  const aspect=container.clientWidth/container.clientHeight,t=sample(time).truck;
  const offset=new THREE.Vector3(-8,4.8,10).applyAxisAngle(new THREE.Vector3(0,1,0),t.yaw);
  const presets={...photoViews,westHall:{pos:[-211,62,45],target:[-111,5,-21]},exit:{pos:aspect<1?[4,181,158]:[4,93,102],target:[4,0,44]},gates:{pos:[-69,112,257],target:[-44,4,49]},gate1:{pos:[-137,9,99],target:[-137,2,66]},gate2:{pos:[48,9,99],target:[48,2,66]},overview:{pos:aspect<1?[-165,228,390]:[-158,155,246],target:[-44,6,7]},right:{pos:[-53,44,83],target:[0,6,7]},left:{pos:[-121,48,94],target:[-85,7,6]},bridge:{pos:[-53,17,41],target:[-35.3,5.2,16]},ground:{pos:[42,2.9,29],target:[-23,5,8]},circulation:{pos:[-22,25,61],target:[-36,2.8,28.5]},warehouse:{pos:[84,28,9],target:[19,7,-24]},entrance:{pos:[-20,15,66],target:[-31,3.8,33]},approach:{pos:[-31,2.7,63],target:[-33,4.1,25]},dock:{pos:[-12,20,27],target:[DOCK_X,2,9]},truck:{pos:[t.x+offset.x,offset.y,t.z+offset.z],target:[t.x,2,t.z-.5]},equipment:{pos:[DOCK_X-4.6,6.6,16],target:[DOCK_X,1.35,8.2]},top:{pos:[-44,333,8],target:[-44,0,8]}};
  if(['circulation','exit'].includes(view)&&!embedded){
    $('#entry-cutaway').checked=true;
  }
  if(view==='equipment')$('#cutaway').checked=true;
  if(view==='truck')$('#cutaway').checked=false;
  if(dockLabel)dockLabel.visible=!embedded&&['overview','top'].includes(view);
  if(onFoot)walkCamera();
  else{
    const v=presets[view];
    controls.enableDamping=false;
    controls.update();
    camera.position.set(...v.pos);controls.target.set(...v.target);controls.update();
    controls.enableDamping=true;
  }
  if(ready)renderState();
  document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('selected',b.dataset.view===view));
}
let doors;
function renderState(){
  const inspectEntrance=!embedded&&$('#entry-cutaway').checked;
  for(const p of entranceCutawayParts)p.visible=!inspectEntrance;
  if(circulationOverlay)circulationOverlay.visible=inspectEntrance;
  const s=sample(time);truck.position.set(s.truck.x,.01,s.truck.z);truck.rotation.y=s.truck.yaw;
  wheels.forEach(w=>w.rotation.x=s.truck.distance/.56);doors[0].rotation.y=-s.doors*Math.PI*.8;doors[1].rotation.y=s.doors*Math.PI*.8;
  beltSections.forEach((part,i)=>{part.position.z=5.65+2.1*(i+1)*s.extension});
  const head=6.85+6.3*s.extension;
  beltTreads.forEach((tread,i)=>{const z=-1+((i*.23-s.beltTravel)%14.95+14.95)%14.95;tread.visible=z<head-.03;tread.position.z=z});
  const cutaway=$('#cutaway').checked;
  for(const group of cutawayParts)group.visible=!cutaway;
  for(const p of s.parcels){
    const mesh=parcels[p.id];mesh.visible=p.mode!=='inside';
    if(p.mode==='truck'){const v=new THREE.Vector3(p.local.x,p.local.y,p.local.z);v.applyAxisAngle(new THREE.Vector3(0,1,0),s.truck.yaw).add(truck.position);mesh.position.copy(v);mesh.rotation.y=s.truck.yaw}
    else if(p.mode!=='inside'){mesh.position.set(p.x,p.y,p.z);mesh.rotation.y=0}
  }
  if(lastTitle!==s.title){$('#phase-title').textContent=s.title;$('#phase-detail').textContent=s.detail;lastTitle=s.title}
  $('#count').textContent=s.completed;$('#dock-status').textContent=s.dockBusy?'作业中':'空闲';$('#belt-status').textContent=s.action;
  $('#run-badge').textContent=s.done?'已完成':playing?'运行中':'已暂停';$('#play').textContent=s.done?'再次演示':playing?'暂停作业':time>0?'继续作业':'开始作业';$('#play').setAttribute('aria-pressed',String(playing));
  $('#timeline').value=time;$('#clock').textContent=format(time)+' / '+format(TOTAL);
  const active=s.done?6:s.phase==='arrive'?0:['reverse','open'].includes(s.phase)?1:s.phase==='extend'?2:s.phase==='unload'?3:['retract','close'].includes(s.phase)?4:5;
  $('#steps').querySelectorAll('li').forEach((el,i)=>{el.classList.toggle('active',i===active);el.classList.toggle('complete',i<active)});
}
const format=t=>`${String(Math.floor(t/60)).padStart(2,'0')}:${String(Math.floor(t%60)).padStart(2,'0')}`;
function toggle(){if(!ready)return;if(time>=TOTAL)time=0;playing=!playing;renderState()}
$('#play').addEventListener('click',toggle);
$('#reset').addEventListener('click',()=>{time=0;playing=false;renderState()});
$('#next').addEventListener('click',()=>{time=nextPhase(time);playing=false;renderState()});
$('#timeline').max=TOTAL;$('#timeline').addEventListener('input',e=>{time=Number(e.target.value);playing=false;renderState()});
$('#speed').addEventListener('change',e=>{speed=Number(e.target.value)});
$('#entry-cutaway').addEventListener('change',()=>{if(ready)renderState()});
$('#cutaway').addEventListener('change',()=>{if(ready)renderState()});
document.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',()=>setView(b.dataset.view)));
document.addEventListener('keydown',e=>{if(embedded)return;if(/INPUT|SELECT|TEXTAREA|BUTTON/.test(e.target.tagName))return;if(e.code==='Space'){e.preventDefault();if(currentView==='walk')$('#walk-play').click();else toggle()}else if(e.code==='KeyR'&&ready){time=0;playing=false;renderState()}});
function syncLightUI(){
  $('#light-time').value=targetHour;$('#light-clock').textContent=formatHour(targetHour);
  document.querySelectorAll('[data-hour]').forEach(b=>{const selected=Math.abs(Number(b.dataset.hour)-targetHour)<.08;b.classList.toggle('selected',selected);b.setAttribute('aria-pressed',String(selected))});
}
function changeLight(hour){targetHour=Number(hour);$('#auto-light').checked=false;syncLightUI()}
$('#light-time').addEventListener('input',e=>changeLight(e.target.value));
document.querySelectorAll('[data-hour]').forEach(b=>b.addEventListener('click',()=>changeLight(b.dataset.hour)));
syncLightUI();
document.addEventListener('visibilitychange',()=>{last=performance.now()});
function frame(now){const dt=Math.min((now-last)/1000,.1);last=now;
  if(ready){
    if($('#auto-light').checked&&!document.hidden){targetHour=(targetHour+dt*.2)%24;syncLightUI()}
    let delta=targetHour-lightHour;if(delta>12)delta-=24;if(delta< -12)delta+=24;
    lightHour=(lightHour+delta*Math.min(1,dt*5)+24)%24;lighting.setHour(lightHour);
  }
if(ready){if(playing&&!document.hidden){time+=dt*speed;if(time>=TOTAL){if($('#loop').checked)time%=TOTAL;else{time=TOTAL;playing=false}}}renderState()}
  if(currentView==='walk'){
    if(ready&&walking&&!document.hidden){
      distance=Math.min(walkLength,distance+dt*1.65*speed);
      if(distance>=walkLength)walking=false;
      walkCamera();
    }
  }else controls?.update();
  renderer?.render(scene,camera);requestAnimationFrame(frame)}
try{
  setupScene();doors=await loadEquipment();for(let i=0;i<CARGO_COUNT;i++)parcels.push(makeParcel(i));
  const gltf=await new GLTFLoader().loadAsync('./logistics-building.glb');
  const remove=[];gltf.scene.traverse(obj=>{if(/Vehicle[_ ]0[1-4]/.test(obj.name)||/Loading.*bay[_ ]07.*dark[_ ]opening/.test(obj.name))remove.push(obj);if(obj.isMesh){obj.castShadow=true;obj.receiveShadow=true;if(obj.material.map)obj.material.map.anisotropy=4}});
  remove.forEach(obj=>obj.removeFromParent());scene.add(gltf.scene);
  gltf.scene.traverse(o=>{if(/Entrance.*(guard.booth.roof|booth.roof.cap|stair.enclosure.front.panels|front.panel.horizontal.joints|front.panel.vertical.joints)/i.test(o.name))entranceCutawayParts.push(o)});
  makeCirculationOverlay();
  ready=true;$('#load-status').textContent='场景已就绪 · 07 号月台';$('#loading').hidden=true;
  for(const id of ['play','reset','next','timeline'])$('#'+id).disabled=false;
  if(embedded){
    time=optionNumber('time',0,0,TOTAL);speed=optionNumber('speed',1,.25,4);
    lightHour=targetHour=optionNumber('hour',12,0,24);
    playing=params.get('autoplay')!=='0';$('#loop').checked=params.get('loop')!=='0';
    $('#auto-light').checked=params.get('autoLight')==='1';
    controls.enabled=params.get('interactive')!=='0';
    const view=params.get('view');setView([...Object.keys(photoViews),'westHall','walk','exit','gates','gate1','gate2','overview','right','left','bridge','ground','warehouse','circulation','entrance','approach','dock','truck','equipment','top'].includes(view)?view:'overview');
    syncLightUI();
  }
  if(!embedded&&(['westHall','walk','exit'].includes(params.get('view'))||Object.hasOwn(photoViews,params.get('view'))))setView(params.get('view'));
  lighting.setHour(lightHour);renderState();requestAnimationFrame(frame);
}catch(error){console.error(error);$('#load-status').textContent='场景加载失败';$('#loading').textContent='无法加载 3D 场景。请检查浏览器 WebGL 支持及本地文件，或打开右上角的静态建筑预览。'}
