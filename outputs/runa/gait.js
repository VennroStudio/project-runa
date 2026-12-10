'use strict';

// Retarget the captured torso motion and solve each stride against the floor
// using this avatar’s leg lengths and the shape of its shoes.
function createGait(vrm, bones, clip, bounds) {
  const {Vector3, Quaternion} = Runa3D;
  const point = new Vector3(), target = new Vector3();
  const parentWorld = new Quaternion();
  const hips = bones.hips;
  const restX = hips.position.x;
  const neck=bones.neck || bones.head;
  const neckHeight=neck.getWorldPosition(point).y-hips.getWorldPosition(target).y;
  const spineHeight=neck.getWorldPosition(point).y-bones.spine.getWorldPosition(target).y;
  const spinePitch=Math.atan2(hips.getWorldPosition(target).z-neck.getWorldPosition(point).z
    +neckHeight*.035,Math.max(.001,spineHeight));
  const length = (a,b) => bones[b].getWorldPosition(point).distanceTo(bones[a].getWorldPosition(target));
  const leg = length('leftUpperLeg','leftLowerLeg')+length('leftLowerLeg','leftFoot');
  const samples = new Float32Array(clip.frames[0].length);
  const floorSample=new Float32Array(3);
  const height = bounds.max.y-bounds.min.y;
  // Collect the sole outline from the actual mesh. Its lowest point changes
  // from heel to toe throughout stance, even when the ankle moves upward.
  const shoes=['leftFoot','rightFoot'].map(name=>{
    const footBones=new Set();
    vrm.humanoid.getRawBoneNode(name).traverse(b=>footBones.add(b));
    return {bone:bones[name],footBones,points:new Map()};
  });
  vrm.scene.traverse(mesh=>{
    if(!mesh.isSkinnedMesh)return;
    const g=mesh.geometry,attrs=g.attributes;
    if(!attrs.skinWeight)return;
    const sides=mesh.skeleton.bones.map(b=>shoes.findIndex(shoe=>shoe.footBones.has(b)));
    const ids=g.index?.array||Array.from({length:attrs.position.count},(_,i)=>i);
    for(const i of new Set(ids)){
      let strongest=.05,side=-1;
      for(let j=0;j<4;j++){
        const w=attrs.skinWeight.getComponent(i,j),idx=attrs.skinIndex.getComponent(i,j);
        if(w>strongest && sides[idx]>=0){side=sides[idx];strongest=w;}
      }
      if(side<0)continue;
      mesh.getVertexPosition(i,point).applyMatrix4(mesh.matrixWorld);
      const shoe=shoes[side];
      const bucket=Math.floor(point.z/(height*.008))*1024+Math.floor(point.x/(height*.012));
      const prev=shoe.points.get(bucket);
      if(!prev || point.y<prev.y)shoe.points.set(bucket,point.clone());
    }
  });
  for(const shoe of shoes){
    let floor=Infinity;
    for(const p of shoe.points.values())floor=Math.min(floor,p.y);
    shoe.sole=Array.from(shoe.points.values()).filter(p=>p.y<floor+height*.038)
      .map(p=>shoe.bone.worldToLocal(p));
    if(!shoe.sole.length){
      shoe.bone.getWorldPosition(point);point.y=bounds.min.y;
      shoe.sole.push(shoe.bone.worldToLocal(point.clone()));
    }
  }
  function floorOffset() {
    let floor = Infinity;
    for(const {bone,sole} of shoes){
      bone.updateWorldMatrix(true,false);
      for(const p of sole) floor=Math.min(floor,point.copy(p).applyMatrix4(bone.matrixWorld).y);
    }
    return Number.isFinite(floor) ? bounds.min.y-floor : 0;
  }
  function apply(phase, weight) {
    const f=phase*clip.frames.length, i=Math.floor(f), t=f-i;
    const a=clip.frames[i], b=clip.frames[(i+1)%clip.frames.length];
    for(let k=0;k<a.length;k++) samples[k]=a[k]+(b[k]-a[k])*t;
    const ground=clip.floorFrames[i],next=clip.floorFrames[(i+1)%clip.frames.length];
    for(let k=0;k<floorSample.length;k++)floorSample[k]=ground[k]+(next[k]-ground[k])*t;
    const [pelvis,shoulders,up]=[30,33,36];
    const tilt=(i)=>Math.atan2(samples[i+1],samples[i]);
    const twist=(i)=>-Math.atan2(samples[i+2],samples[i]);
    hips.position.x=restX+leg*samples[39]*.55*weight;
    hips.rotation.set(0,twist(pelvis)*.70*weight,tilt(pelvis)*.44*weight);
    // Align the neck over the hips in the avatar's bind pose. A capture's
    // absolute spine direction also contains the performer's resting lean.
    bones.spine.rotation.set((spinePitch+Math.atan2(samples[up+2],samples[up+1])*.28)*weight,
      (twist(shoulders)-twist(pelvis))*weight,(tilt(shoulders)-tilt(pelvis))*.48*weight);
  }
  function reset(){
    hips.position.x=restX;hips.rotation.set(0,0,0);
  }
  const cycleLength=leg*1.25;
  const local=(bone,out)=>vrm.scene.worldToLocal(bone.getWorldPosition(out));
  const legs=shoes.map(({bone:ankle,sole},index)=>{
    const side=index===0?'left':'right';
    const hip=bones[side+'UpperLeg'],knee=bones[side+'LowerLeg'];
    return {hip,knee,ankle,sole,rest:local(ankle,new Vector3()),goal:new Vector3(),entry:new Vector3(),entryRotation:new Quaternion(),shoeRotation:new Quaternion(),pitch:0,thigh:knee.position.length(),shin:ankle.position.length(),
      hipAxis:knee.position.clone().normalize(),kneeAxis:ankle.position.clone().normalize()};
  });
  const start=new Vector3(), joint=new Vector3(), endPoint=new Vector3();
  const axis=new Vector3(), bend=new Vector3(), solePoint=new Vector3();
  const footRotation=new Quaternion(), localRotation=new Quaternion();
  const smooth=x=>{x=Math.max(0,Math.min(x,1));return x*x*(3-2*x);};
  function aim(bone,rest,from,to){
    target.subVectors(to,from).normalize().applyQuaternion(vrm.scene.quaternion);
    bone.parent.getWorldQuaternion(parentWorld).invert();
    bone.quaternion.setFromUnitVectors(rest,target.applyQuaternion(parentWorld));
  }
  function begin(){
    for(const l of legs){
      local(l.ankle,l.entry);
      l.entry.y+=vrm.scene.position.y;
      l.ankle.getWorldQuaternion(l.entryRotation);
      l.entryRotation.premultiply(parentWorld.copy(vrm.scene.quaternion).invert());
    }
  }
  // Lay each track out in floor coordinates. In stance, every metre the
  // window travels takes exactly a metre off the supporting shoe's track.
  function walkHeight(phase,weight,opening,strideScale=1){
    let lift=weight*leg*(floorSample[0]*.58+.004);
    for(const [index,l] of legs.entries()){
      const t=(phase+index*.5)%1, swing=Math.max(0,(t-.60)/.40);
      const transfer=swing*swing*(3-2*swing);
      const foot=index===0?6:21;
      const capturedPitch=Math.atan2(-samples[foot+1],samples[foot+2])-.23;
      const pitch=Math.max(-.22,Math.min(.70,capturedPitch*(capturedPitch>0?.60:.44)));
      l.pitch=pitch*weight;
      localRotation.setFromAxisAngle(axis.set(1,0,0),l.pitch);
      l.shoeRotation.copy(l.entryRotation).slerp(localRotation,opening);
      let lowest=Infinity, roll=0;
      for(const sample of l.sole){
        solePoint.copy(sample).applyQuaternion(localRotation);
        if(solePoint.y<lowest){
          lowest=solePoint.y;
          roll=sample.z-solePoint.z;
        }
      }
      const clearance=leg*.60*floorSample[index+1]*smooth(swing/.18)*smooth((1-swing)/.16);
      l.goal.copy(l.rest);
      l.goal.x+=(restX-l.rest.x)*.34*weight;
      l.goal.z+=cycleLength*strideScale*(.28-t+transfer)*weight+roll;
      l.goal.y=(Number.isFinite(lowest)?bounds.min.y-lowest:l.rest.y)+clearance*weight;
      l.goal.lerp(l.entry,1-opening);
      local(l.hip,start);
      const span=(l.thigh+l.shin)*(1-.003*weight);
      const dx=l.goal.x-start.x,dz=l.goal.z-start.z;
      lift=Math.min(lift,l.goal.y+Math.sqrt(Math.max(0,span*span-dx*dx-dz*dz))-start.y);
    }
    return lift;
  }
  function plant(){
    for(const [index,l] of legs.entries()){
      local(l.hip,start);
      endPoint.copy(l.goal);
      endPoint.y-=vrm.scene.position.y;
      footRotation.copy(vrm.scene.quaternion).multiply(l.shoeRotation);
      axis.subVectors(endPoint,start);
      const d=Math.min(l.thigh+l.shin-.00005,Math.max(.0001,axis.length()));
      axis.normalize();
      // Bend the knee toward the toes throughout stance and swing.
      bend.set(index===0?.045:-.045,0,1);
      bend.addScaledVector(axis,-bend.dot(axis)).normalize();
      const along=(l.thigh*l.thigh-l.shin*l.shin+d*d)/(2*d);
      joint.copy(start).addScaledVector(axis,along).addScaledVector(bend,Math.sqrt(Math.max(0,l.thigh*l.thigh-along*along)));
      aim(l.hip,l.hipAxis,start,joint);
      local(l.knee,joint);aim(l.knee,l.kneeAxis,joint,endPoint);
      l.ankle.parent.getWorldQuaternion(parentWorld).invert();
      l.ankle.quaternion.copy(parentWorld).multiply(footRotation);
    }
  }
  reset();
  return {cycleLength,begin,apply,floorOffset,walkHeight,plant,reset};
}
