'use strict';

// The dance tracks describe the performer, whose dress, head and arm lengths
// differ from the avatar's. Measure cross sections of the dressed bind pose
// and attach them to the joints that move those regions during the dance.
function createDanceContact(T,vrm,bones,height){
  const vec=()=>new T.Vector3(), point=vec();
  const raw=name=>vrm.humanoid.getRawBoneNode(name);
  const hipY=bones.hips.getWorldPosition(point).y;
  const neck=bones.neck || bones.head, chest=bones.upperChest || bones.chest || bones.spine;
  const neckY=neck.getWorldPosition(point).y;
  const spacing=height*.022;
  function volume(node,bottom,top){
    const count=Math.ceil((top-bottom)/spacing)+1;
    return {node,bottom,top,step:(top-bottom)/(count-1),rows:Array.from({length:count},()=>[]),
      bind:node.matrixWorld.clone(),toBind:node.matrixWorld.clone(),toWorld:new T.Quaternion()};
  }
  const dress=volume(bones.hips,hipY-height*.29,hipY+height*.082);
  const trunk=volume(chest,hipY+height*.032,neckY+height*.022);
  const face=volume(bones.head,neckY-height*.019,neckY+height*.30);
  const volumes=[dress,trunk,face];
  const owners=new Map(Object.keys(bones).map(name=>[raw(name),name]));
  function bodyRegion(bone){
    // Hair spring chains can extend below the skirt. The face collider uses
    // head skin only. The skirt's secondary bones descend from the pelvis.
    const original=bone;
    while(bone && !owners.has(bone))bone=bone.parent;
    const name=owners.get(bone);
    if(name==='head')return original===bone?'face':'';
    if(name && /^(hips|spine|chest|upperChest|neck|(left|right)(Shoulder|UpperLeg))$/.test(name))return 'body';
    return '';
  }
  vrm.scene.traverse(mesh=>{
    if(!mesh.isSkinnedMesh)return;
    const g=mesh.geometry,attrs=g.attributes;
    if(!attrs.skinWeight)return;
    const regions=mesh.skeleton.bones.map(bodyRegion);
    const ids=g.index?new Set(g.index.array):Array.from({length:attrs.position.count},(_,i)=>i);
    for(const id of ids){
      let joint=0;
      for(let j=1;j<4;j++)if(attrs.skinWeight.getComponent(id,j)>attrs.skinWeight.getComponent(id,joint))joint=j;
      const region=regions[attrs.skinIndex.getComponent(id,joint)];
      if(!region)continue;
      mesh.getVertexPosition(id,point).applyMatrix4(mesh.matrixWorld);
      for(const v of volumes){
        if((v===face)!==(region==='face') || point.y<v.bottom || point.y>v.top)continue;
        const i=Math.round((point.y-v.bottom)/v.step);
        v.rows[i].push([point.x,point.z]);
      }
    }
  });
  for(const v of volumes){
    v.rows=v.rows.map(samples=>{
      if(!samples.length)return null;
      let lx=Infinity,hx=-Infinity,lz=Infinity,hz=-Infinity;
      for(const [x,z] of samples){lx=Math.min(lx,x);hx=Math.max(hx,x);lz=Math.min(lz,z);hz=Math.max(hz,z);}
      const cx=(lx+hx)/2,cz=(lz+hz)/2;
      const rx=Math.max(height*.012,(hx-lx)/2),rz=Math.max(height*.012,(hz-lz)/2);
      // Sparse rings at the neckline should still cover the facing triangles.
      let scale=1;
      for(const [x,z] of samples)scale=Math.max(scale,Math.hypot((x-cx)/rx,(z-cz)/rz));
      return {x:cx,z:cz,rx:rx*scale,rz:rz*scale};
    });
    const first=v.rows.findIndex(Boolean),last=v.rows.findLastIndex(Boolean);
    if(first<0){v.rows=[];continue;}
    v.rows=v.rows.slice(first,last+1);
    v.bottom+=first*v.step;
    v.top=v.bottom+(v.rows.length-1)*v.step;
    for(let i=1;i<v.rows.length;i++)if(!v.rows[i])v.rows[i]=v.rows[i-1];
  }

  const arms=['left','right'].map(side=>{
    const shoulder=bones[side+'UpperArm'],elbow=bones[side+'LowerArm'],hand=bones[side+'Hand'];
    const probes=[];
    function probe(from,to,t,radius,bend){
      if(from && to)probes.push({from,to,t,radius:radius*height,bend});
    }
    probe(shoulder,elbow,.67,.026,false);
    probe(shoulder,elbow,.95,.027,false);
    for(const t of [.20,.45,.68,.88,1])probe(elbow,hand,t,.022,true);
    const middle=bones[side+'MiddleProximal'];
    probe(hand,middle,.55,.026,true);
    for(const finger of ['Thumb','Index','Middle','Ring','Little']){
      const tip=bones[side+finger+'Distal'];
      probe(hand,tip,.70,.012,true);
      // Distal nodes lie behind the nail tip.
      probe(hand,tip,1.15,.009,true);
    }
    return {shoulder,elbow,probes,offsets:[new T.Quaternion(),new T.Quaternion()],
      captured:[new T.Quaternion(),new T.Quaternion()]};
  });
  const a=vec(),b=vec(),sample=vec(),normal=vec(),local=vec(),winner=vec(),at=vec();
  const pivot=vec(),lever=vec(),axis=vec(),parentQ=new T.Quaternion(),delta=new T.Quaternion();
  function contact(v,p,r){
    if(!v.rows.length)return 0;
    local.copy(p).applyMatrix4(v.toBind);
    if(local.y<v.bottom-r || local.y>v.top+r)return 0;
    const row=Math.min(v.rows.length-1,Math.max(0,(local.y-v.bottom)/v.step));
    const i=Math.floor(row),t=row-i,lo=v.rows[i],hi=v.rows[Math.min(i+1,v.rows.length-1)];
    const x=local.x-(lo.x+(hi.x-lo.x)*t),z=local.z-(lo.z+(hi.z-lo.z)*t);
    const rx=lo.rx+(hi.rx-lo.rx)*t+r,rz=lo.rz+(hi.rz-lo.rz)*t+r;
    const ratio=Math.hypot(x/rx,z/rz);
    if(ratio>=1)return 0;
    normal.set(x/(rx*rx),0,z/(rz*rz));
    if(ratio<1e-5)normal.set(0,0,1);
    normal.normalize().applyQuaternion(v.toWorld);
    return Math.min((1-ratio)*Math.min(rx,rz),local.y-v.bottom+r,v.top-local.y+r);
  }
  function steer(joint,p,n,depth){
    joint.getWorldPosition(pivot);
    lever.subVectors(p,pivot);
    axis.crossVectors(lever,n);
    const arm=axis.length();
    if(arm<height*.018)return;
    const angle=Math.min(.14,depth/arm);
    joint.parent.getWorldQuaternion(parentQ).invert();
    axis.multiplyScalar(1/arm).applyQuaternion(parentQ);
    joint.quaternion.premultiply(delta.setFromAxisAngle(axis,angle));
  }
  const neutral=new T.Quaternion();
  let previousTime=-1;
  return function clearArms(dt,age){
    const decay=age<=previousTime?1:1-Math.exp(-dt*12);
    previousTime=age;
    for(const v of volumes){
      v.node.updateWorldMatrix(true,false);
      v.toBind.copy(v.node.matrixWorld).invert().premultiply(v.bind);
      v.toWorld.setFromRotationMatrix(v.toBind).invert().normalize();
    }
    for(const {shoulder,elbow,probes,offsets,captured} of arms){
      // Retain a contact around corners of the silhouette. This prevents a
      // wrist from switching sides as the chest turns through the nearest normal.
      captured[0].copy(shoulder.quaternion).invert();
      captured[1].copy(elbow.quaternion).invert();
      shoulder.quaternion.premultiply(offsets[0].slerp(neutral,decay));
      elbow.quaternion.premultiply(offsets[1].slerp(neutral,decay));
      for(let pass=0;pass<12;pass++){
        shoulder.updateWorldMatrix(true,true);
        let deepest=0,bend=false;
        for(const probe of probes){
          a.setFromMatrixPosition(probe.from.matrixWorld);b.setFromMatrixPosition(probe.to.matrixWorld);
          sample.copy(a).lerp(b,probe.t);
          for(const v of volumes){
            const depth=contact(v,sample,probe.radius);
            if(depth>deepest){deepest=depth;winner.copy(normal);at.copy(sample);bend=probe.bend;}
          }
        }
        if(deepest<=height*.00045)break;
        steer(shoulder,at,winner,deepest*(bend?.54:1));
        if(bend)steer(elbow,at,winner,deepest*.46);
      }
      offsets[0].copy(shoulder.quaternion).multiply(captured[0]).normalize();
      offsets[1].copy(elbow.quaternion).multiply(captured[1]).normalize();
    }
  };
}
