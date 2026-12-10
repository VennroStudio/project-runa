'use strict';

// Drive VRoid skirt panels in the pelvis frame. The front follows the thigh,
// the rear hangs from the seat, and the side panels bridge those two surfaces.
function createSkirtDrape(T,vrm,bones,height,profile) {
  const vec=()=>new T.Vector3(), quat=()=>new T.Quaternion();
  const hips=bones.hips, hipPos=hips.getWorldPosition(vec());
  const restHip=hips.getWorldQuaternion(quat()), unbind=restHip.clone().invert();
  const panels=[];
  for(const {chain,section} of profile.chains){
    const coords=chain.map(node=>node.getWorldPosition(vec()).sub(hipPos).applyQuaternion(unbind));
    const orientation=chain.map(node=>unbind.clone().multiply(node.getWorldQuaternion(quat())));
    panels.push({chain,coords,hingeBind:chain[2].position.clone(),orientation,section,side:Math.sign(coords[0].x),pitch:0});
  }
  const point=vec(),axis=vec(),direction=vec(),thigh=vec();
  const anchorRotation=quat(),parentInverse=quat(),angle=quat(),delta=quat(),world=quat();
  const xAxis=new T.Vector3(1,0,0);
  return function drape(seated,dt){
    if(!panels.length)return;
    hips.getWorldPosition(hipPos);hips.getWorldQuaternion(anchorRotation);
    const inverse=parentInverse.copy(anchorRotation).invert();
    function pitch(side){
      side=side>0?'left':'right';
      bones[side+'LowerLeg'].getWorldPosition(thigh).sub(bones[side+'UpperLeg'].getWorldPosition(point)).applyQuaternion(inverse);
      return Math.atan2(-thigh.z,-thigh.y);
    }
    const left=pitch(1),right=pitch(-1);
    for(const panel of panels){
      const {chain,coords,orientation,section,side}=panel;
      const front=section==='Front',back=section==='Back';
      const leg=side>0?left:right;
      const follow=front?Math.min(.11,leg)*.81:back?Math.max(-.13,leg)*.69:leg*.31;
      panel.pitch+=(follow-panel.pitch)*(dt===0?1:1-Math.exp(-dt*13));
      const root=chain[0];
      // The lap slopes to the crossed knee, with the fabric falling over it.
      point.copy(coords[0]);
      direction.set((front?.059:back?.047:.107)*side-(front?.017:0),
                    front?.044:back?-.008:.006,front?.095:back?-.074:.019).multiplyScalar(height);
      point.lerp(direction,seated).applyQuaternion(anchorRotation).add(hipPos);
      root.position.copy(root.parent.worldToLocal(point));
      for(let j=0;j<Math.min(chain.length-1,3);j++){
        const bone=chain[j];
        if(j===2 && front){
          // The lap bends at the front of the knee. Anchor the fold there so the
          // front hem hangs down instead of flaring up like a standing skirt.
          bone.position.copy(panel.hingeBind);
          if(seated>0){
            point.set(side*.067-.024,.046,.208).multiplyScalar(height)
                 .applyQuaternion(anchorRotation).add(hipPos);
            bone.position.lerp(bone.parent.worldToLocal(point),seated);
          }
        }
        axis.subVectors(coords[j+1],coords[j]);
        if(axis.lengthSq()<1e-8){
          delta.identity();
        }else{
          axis.normalize();
          angle.setFromAxisAngle(xAxis,panel.pitch*(j===1?1:.86));
          direction.copy(axis).applyQuaternion(angle);
          if(seated>.00001){
            if(front)point.set(j===1?-.10:-.04,j===1?.08:-1,j===1?1:.18);
            else if(back)point.set(side*.16,-1,j===1?.08:.35);
            else point.set(side*(j===1?.36:.18),j===1?-.38:-.75,j===1?.80:.62);
            direction.lerp(point.normalize(),seated).normalize();
          }
          delta.setFromUnitVectors(axis,direction);
        }
        world.copy(anchorRotation).multiply(delta).multiply(orientation[j]);
        bone.parent.getWorldQuaternion(parentInverse).invert();
        bone.quaternion.copy(parentInverse).multiply(world);
        // VRM spring joints maintain their local matrices manually.
        bone.updateMatrix();
      }
    }
  };
}
