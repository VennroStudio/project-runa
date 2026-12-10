'use strict';

// Captures store rotations in stage coordinates. Resolve them against the
// avatar's actual parent hierarchy so optional VRM chest/shoulder bones work.
function createDance(T,vrm,bones,height,clips){
  const origin=bones.hips.position.clone();
  const sceneRotation=new T.Quaternion(), parentRotation=new T.Quaternion();
  const rotation=new T.Quaternion(), nextRotation=new T.Quaternion();
  const stageOffset=new T.Vector3(), hipOffset=new T.Vector3();
  const rest=new Map();
  function hierarchyDepth(node){
    let depth=0;
    for(let n=node.parent;n;n=n.parent)depth++;
    return depth;
  }
  const scores={};
  for(const [name,clip] of Object.entries(clips)){
    const tracks=[];
    for(const [index,boneName] of clip.bones.entries()){
      const node=bones[boneName];
      if(!node)continue;
      if(!rest.has(node))rest.set(node,node.quaternion.clone());
      const bind=node.getWorldQuaternion(new T.Quaternion());
      bind.premultiply(vrm.scene.getWorldQuaternion(sceneRotation).invert());
      tracks.push({node,bind,depth:hierarchyDepth(node),offset:3+4*index});
    }
    tracks.sort((a,b)=>a.depth-b.depth);
    scores[name]={clip,tracks};
  }

  const ease=t=>{t=Math.max(0,Math.min(1,t));return t*t*(3-2*t);};
  const frame={weight:0};
  function sample(name,time){
    const {clip,tracks}=scores[name];
    const count=clip.frames.length;
    const cursor=Math.max(0,time)*clip.fps%count;
    const i=Math.floor(cursor);
    frame.a=clip.frames[i];
    frame.b=clip.frames[(i+1)%count];
    frame.tracks=tracks;
    frame.alpha=cursor-i;
    frame.weight=ease(time/.34);
    return frame;
  }

  function apply(f){
    const {a,b,alpha,weight}=f;
    vrm.scene.getWorldQuaternion(sceneRotation);
    stageOffset.fromArray(a).lerp(hipOffset.fromArray(b),alpha).multiplyScalar(height*weight);
    bones.hips.parent.getWorldQuaternion(parentRotation).invert();
    stageOffset.applyQuaternion(sceneRotation).applyQuaternion(parentRotation);
    bones.hips.position.copy(origin).add(stageOffset);
    for(const {node,bind,offset} of f.tracks){
      rotation.fromArray(a,offset).slerp(nextRotation.fromArray(b,offset),alpha).normalize();
      node.parent.getWorldQuaternion(parentRotation).invert();
      rotation.multiply(bind).premultiply(sceneRotation).premultiply(parentRotation);
      node.quaternion.slerp(rotation,weight);
    }
  }

  function reset(){
    bones.hips.position.copy(origin);
    for(const [node,q] of rest)node.quaternion.copy(q);
  }
  return {sample,apply,reset};
}
