'use strict';

// Inspect the bind pose once, while all original spring joints are still at rest.
function createRigProfile(T,vrm,bones,bounds) {
  const height=bounds.max.y-bounds.min.y;
  const point=new T.Vector3(), waist=bones.hips.getWorldPosition(new T.Vector3());
  const raw=name=>vrm.humanoid.getRawBoneNode(name);
  const humanoid=new Set(Object.keys(bones).map(raw));
  const springNodes=new Set();
  for(const joint of vrm.springBoneManager?.joints || []){springNodes.add(joint.bone);springNodes.add(joint.child);}
  const chains=[], panelBones=new Set(), candidates=new Set();
  for(const name of ['hips','leftUpperLeg','rightUpperLeg']){
    for(const root of raw(name).children){
      if(!root.isBone || humanoid.has(root))continue;
      const chain=[root];
      let child=root;
      while(child.children.length===1 && (child.children[0].isBone || springNodes.has(child.children[0])) && !humanoid.has(child.children[0])){
        child=child.children[0];chain.push(child);
      }
      if(chain.length<3)continue;
      const start=root.getWorldPosition(new T.Vector3()).sub(waist);
      const end=child.getWorldPosition(point).sub(waist);
      if(Math.abs(start.y)>height*.15 || start.y-end.y<height*.09)continue;
      const section=Math.abs(start.z)>Math.abs(start.x)*.76?(start.z>0?'Front':'Back'):'Side';
      candidates.add({chain,section});
    }
  }
  const weights=new Map(),layers=new Map(), samples=[];
  let rigidHem=false;
  const axes=[[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1],
    [1,1,1],[1,-1,1],[-1,1,1],[-1,-1,1],[1,1,-1],[1,-1,-1],[-1,1,-1],[-1,-1,-1]];
  const names=new Map(Object.keys(bones).map(name=>[raw(name),name]));
  const rawHips=raw('hips'),head=raw('head'),footNodes=new Set([raw('leftFoot'),raw('rightFoot'),raw('leftToes'),raw('rightToes')]);
  const headChildren=new Set();head.traverse(n=>headChildren.add(n));
  const hipHalf=Math.abs(bones.leftUpperLeg.getWorldPosition(point).x-waist.x);
  const thigh=bones.leftUpperLeg.getWorldPosition(point).distanceTo(bones.leftLowerLeg.getWorldPosition(new T.Vector3()));
  const seatCloud=[];
  vrm.scene.traverse(mesh=>{
    if(!mesh.isMesh || !mesh.visible)return;
    const g=mesh.geometry,attr=g.attributes;
    if(!attr.position)return;
    const ids=g.index?.array || Array.from({length:attr.position.count},(_,i)=>i);
    const groups=new Map(),meshBones=new Set(), bridges=new Set();
    const x=[], y=[];
    for(const id of new Set(ids)){
      mesh.getVertexPosition(id,point).applyMatrix4(mesh.matrixWorld);
      const px=point.x-waist.x,py=point.y-waist.y;
      x[id]=px;y[id]=py;
      let dominant=null,maxWeight=0;
      if(mesh.isSkinnedMesh && attr.skinWeight){
        for(let j=0;j<4;j++){
          const w=attr.skinWeight.getComponent(id,j);
          if(w<=.001)continue;
          const bone=mesh.skeleton.bones[attr.skinIndex.getComponent(id,j)];
          if(w>maxWeight){maxWeight=w;dominant=bone;}
          if(py<height*.075 && py> -height*.4){
            meshBones.add(bone);
            weights.set(bone,(weights.get(bone)||0)+w);
          }
        }
      }
      if(dominant===rawHips && py<0 && py> -thigh*.43 &&
         Math.abs(px)<hipHalf*1.6 && point.z<waist.z)seatCloud.push(-py);
      // Retain directional hull samples per skin joint including static meshes.
      let group=groups.get(dominant);
      if(!group){
        group={scores:axes.map(()=>-Infinity),ids:new Array(axes.length)};
        groups.set(dominant,group);
      }
      for(let j=0;j<axes.length;j++){
        const a=axes[j],score=point.x*a[0]+point.y*a[1]+point.z*a[2];
        if(score>group.scores[j]){group.scores[j]=score;group.ids[j]=id;}
      }
    }
    for(const [bone,group] of groups){
      const samplesFace=headChildren.has(bone) && (bone===head || humanoid.has(bone));
      let ancestor=bone;
      while(ancestor && !names.has(ancestor))ancestor=ancestor.parent;
      const name=names.get(ancestor)||'hips';
      let region=name.replace(/(Thumb|Index|Middle|Ring|Little).*/,'Hand');
      if(headChildren.has(bone) && bone!==head && !humanoid.has(bone)){
        bone.getWorldPosition(point);
        region='hair-'+Math.round((point.x-waist.x)/(height*.055))+'-'+Math.round((point.y-waist.y)/(height*.095));
      }
      for(const id of new Set(group.ids))samples.push({mesh,id,region,face:samplesFace,foot:footNodes.has(bone)});
    }
    // A continuous panel between the thighs well below the crotch is evidence
    // of a skirt even if the mesh has no secondary bones or descriptive names.
    for(let i=0;i<ids.length;i+=3){
      const a=ids[i],b=ids[i+1],c=ids[i+2];
      const yMid=(y[a]+y[b]+y[c])/3;
      if(yMid> -thigh*.65 || yMid< -thigh*1.85)continue;
      if(Math.min(x[a],x[b],x[c])<=0 && Math.max(x[a],x[b],x[c])>=0){
        bridges.add(Math.round(yMid/(height*.022)));
      }
    }
    if(bridges.size>=3)rigidHem=true;
    layers.set(mesh,meshBones);
  });
  for(const entry of candidates){
    if(!entry.chain.some(b=>(weights.get(b)||0)>1))continue;
    chains.push(entry);
    for(const b of entry.chain)panelBones.add(b);
  }
  // A single hanging strap or tail is insufficient evidence for a skirt.
  if(chains.length<3 || new Set(chains.map(c=>c.section)).size<2){chains.length=0;panelBones.clear();}
  const garmentMeshes=new Set([...layers].filter(([,used])=>[...used].some(b=>panelBones.has(b))).map(([mesh])=>mesh));
  seatCloud.sort((a,b)=>a-b);
  const seatDepth=seatCloud.length?Math.min(thigh*.32,Math.max(thigh*.13,seatCloud[Math.floor(seatCloud.length*.85)])):thigh*.24;
  return {chains,panelBones,garmentMeshes,samples,seatDepth,kind:chains.length?'panels':rigidHem?'rigid':'legs',
    lining:garmentMeshes.size>1 && chains.some(p=>p.section==='Front')};
}

function createAvatarBounds(T,profile,bones,camera,canvas,send){
  const pt=new T.Vector3(), propBox=new T.Box3(), cache=new Map();
  let time=Infinity,last='';
  return (dt,pose,seatY,seated,baseHeight,offeredSide=0,movie=null)=>{
    time+=dt;
    if(time<1/12 && cache.has(pose))return;
    time=0;
    camera.updateMatrixWorld();
    const w=innerWidth,h=innerHeight;
    const offset=canvas.isConnected && canvas.style.transform?canvas.getBoundingClientRect():null;
    let left=Infinity,top=Infinity,right=-Infinity,bottom=-Infinity,sole=-Infinity;
    let fl=Infinity,ft=Infinity,fr=-Infinity,fb=-Infinity;
    function project(){
      pt.project(camera);
      pt.x=w*(1+pt.x)/2+(offset?.left||0);pt.y=h*(1-pt.y)/2+(offset?.top||0);
    }
    const regions=new Map();
    for(const {mesh,id,face,foot,region} of profile.samples){
      mesh.getVertexPosition(id,pt).applyMatrix4(mesh.matrixWorld);project();
      left=Math.min(left,pt.x);right=Math.max(right,pt.x);
      top=Math.min(top,pt.y);bottom=Math.max(bottom,pt.y);
      let r=regions.get(region);
      if(!r){r=[pt.x,pt.y,pt.x,pt.y];regions.set(region,r);}
      else{r[0]=Math.min(r[0],pt.x);r[1]=Math.min(r[1],pt.y);r[2]=Math.max(r[2],pt.x);r[3]=Math.max(r[3],pt.y);}
      if(foot)sole=Math.max(sole,pt.y);
      if(face){fl=Math.min(fl,pt.x);fr=Math.max(fr,pt.x);ft=Math.min(ft,pt.y);fb=Math.max(fb,pt.y);}
    }
    if(movie){
      for(const prop of [movie.chair,movie.tub]){
        prop.updateWorldMatrix(true,true);
        propBox.setFromObject(prop);
        pt.set(propBox.min.x,propBox.max.y,0);project();
        const l=pt.x,t=pt.y;
        pt.set(propBox.max.x,propBox.min.y,0);project();
        regions.set(prop,[l,t,pt.x,pt.y]);
        left=Math.min(left,l);right=Math.max(right,pt.x);
        top=Math.min(top,t);bottom=Math.max(bottom,pt.y);
      }
    }
    if(!Number.isFinite(left))return;
    const joint=name=>{bones[name].getWorldPosition(pt);project();return [Math.round(pt.x),Math.round(pt.y)];};
    function palmTarget(side){
      const wrist=joint(side+'Hand');
      const knuckle=bones[side+'MiddleProximal']?joint(side+'MiddleProximal'):wrist;
      const dx=knuckle[0]-wrist[0],dy=knuckle[1]-wrist[1];
      return [Math.round(wrist[0]+.72*dx),Math.round(wrist[1]+.72*dy),
        Math.max(5,Math.round(baseHeight*.015),Math.round(Math.hypot(dx,dy)*.64))];
    }
    pt.set(0,seatY,0);project();
    const data={pose,width:w,height:h,preferredAspect:profile.preferredAspect,left:Math.floor(left),top:Math.floor(top),right:Math.ceil(right),bottom:Math.ceil(bottom),
      seat:Math.round(pt.y),sole:Math.round(Number.isFinite(sole)?sole:bottom),head:joint('head'),
      hands:[joint('leftHand'),joint('rightHand')]};
    if(offeredSide)data.palms=offeredSide>0?[palmTarget('left'),null]:[null,palmTarget('right')];
    data.regions=[...regions.values()].map(r=>[Math.floor(r[0]),Math.floor(r[1]),Math.ceil(r[2]),Math.ceil(r[3])]);
    if(Number.isFinite(fl))data.face=[Math.floor(fl),Math.floor(ft),Math.ceil(fr),Math.ceil(fb)];
    const scale=h/(camera.top-camera.bottom);
    (bones.chest||bones.spine).getWorldPosition(pt);project();
    const cx=pt.x,cy=pt.y;
    data.actions={};
    for(const [kind,a] of Object.entries(profile.sweeps[seated>.50?1:0])){
      const sweep=[Math.floor(Math.min(left,cx+a[0]*scale)),Math.floor(Math.min(top,cy-a[3]*scale)),
        Math.ceil(Math.max(right,cx+a[2]*scale)),Math.ceil(Math.max(bottom,cy-a[1]*scale))];
      if(kind==='think'){
        // At the top edge the marks overlay places this band beside the head.
        sweep[1]=Math.floor(Math.min(sweep[1],top-baseHeight*.128));
        sweep[0]=Math.floor(Math.min(sweep[0],data.head[0]-baseHeight*.12));
        sweep[2]=Math.ceil(Math.max(sweep[2],data.head[0]+baseHeight*.12));
      }
      data.actions[kind]=sweep;
    }
    const key=JSON.stringify(data);
    cache.set(pose,true);
    if(key!==last){last=key;send('avatarBounds',data);}
    if(movie)return data;
  };
}

// Run the actual prop choreography once in model space. Keep the union of
// visible mesh boxes and occupied wrist targets relative to the chest.
function captureWorkSweeps(T,vrm,bones,height,props){
  const sweeps={};
  const point=new T.Vector3(),chest=new T.Vector3(),corner=new T.Vector3();
  const axis=new T.Vector3(0,1,0), box=new T.Box3();
  const anchor=bones.chest||bones.spine;
  const joints=['leftUpperLeg','rightUpperLeg','leftLowerLeg','rightLowerLeg'];
  const saved=joints.map(name=>bones[name].quaternion.clone());
  try{
    for(const seated of [0,1]){
      if(seated){
        bones.leftUpperLeg.rotation.set(-1.85,.12,-.42);bones.rightUpperLeg.rotation.set(-1.50,-.06,.075);
        bones.leftLowerLeg.rotation.x=1.75;bones.rightLowerLeg.rotation.x=1.49;
      }
      const result={};sweeps[seated]=result;
      anchor.getWorldPosition(chest);
      for(const [kind,yaw] of Object.entries({research:0,code:0,paint:-.60,inspect_image:.44,think:.12,computer:Math.PI})){
        props.set(kind,'sweep',1);
        const area=[Infinity,Infinity,-Infinity,-Infinity];
        const include=(p,margin)=>{
          // Include both the frontal approach and the final quarter turn.
          for(const angle of [0,yaw*.5,yaw]){
            corner.copy(p).sub(chest).applyAxisAngle(axis,angle);
            area[0]=Math.min(area[0],corner.x-margin);area[1]=Math.min(area[1],corner.y-margin);
            area[2]=Math.max(area[2],corner.x+margin);area[3]=Math.max(area[3],corner.y+margin);
          }
        };
        let root;
        for(let i=0;i<60;i++){
          if(i===46)props.set(null);
          const f=props.update(.13,true,{x:Math.sin(i*.27),y:Math.cos(i*.31)},seated);
          if(!f)break;
          if(!root)root=vrm.scene.getObjectByName('Runa work props');
          root.updateWorldMatrix(true,true);
          root.traverseVisible(mesh=>{
            if(!mesh.geometry)return;
            if(!mesh.geometry.boundingBox)mesh.geometry.computeBoundingBox();
            box.copy(mesh.geometry.boundingBox).applyMatrix4(mesh.matrixWorld);
            for(const x of [box.min.x,box.max.x])for(const y of [box.min.y,box.max.y])for(const z of [box.min.z,box.max.z]){
              include(point.set(x,y,z),height*.009);
            }
          });
          for(const hand of [f.left,f.right])if(hand.weight>.01)include(hand.wrist,height*.075);
        }
        props.update(0,false);
        if(Number.isFinite(area[0]))result[kind]=area;
      }
    }
  }finally{
    joints.forEach((name,i)=>bones[name].quaternion.copy(saved[i]));
    props.set(null);props.update(0,false);
    vrm.scene.updateMatrixWorld(true);
  }
  return sweeps;
}
