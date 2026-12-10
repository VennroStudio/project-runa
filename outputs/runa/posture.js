'use strict';

// Targets are in the avatar's own frame, independent of which monitor it faces.
function createPosture(T, vrm, bones, height) {
  const vec=()=>new T.Vector3();
  const shoulder=vec(), wrist=vec(), pole=vec(), elbow=vec(), line=vec(), local=vec();
  const current=vec(), goal=vec(), fingerDirection=vec();
  const inverse=new T.Quaternion(), rotation=new T.Quaternion(), identity=new T.Quaternion();
  const position=(bone,out)=>vrm.scene.worldToLocal(bone.getWorldPosition(out));
  // Two points along the outer lock, in head space. Sample the model's own
  // hair at rest so head tracking carries the whole gesture with it.
  const lock=[new T.Vector3(.055,.090,.037),new T.Vector3(.078,.062,-.012)].map(v=>v.multiplyScalar(height));
  const hairSeeds=lock.map(p=>p.clone());
  const nearest=[Infinity,Infinity], sample=vec();
  vrm.scene.traverse(mesh=>{
    if(!mesh.isSkinnedMesh || !/hair/i.test(mesh.material?.name||''))return;
    const geometry=mesh.geometry;
    for(const id of geometry.index?new Set(geometry.index.array):Array.from({length:geometry.attributes.position.count},(_,i)=>i)){
      bones.head.worldToLocal(mesh.localToWorld(mesh.getVertexPosition(id,sample)));
      for(const [i,target] of lock.entries()){
        const seed=hairSeeds[i];
        const d=(sample.x-seed.x)**2+3*(sample.y-seed.y)**2+3*(sample.z-seed.z)**2;
        if(d<nearest[i]){nearest[i]=d;target.copy(sample);}
      }
    }
  });
  const armData=['right','left'].map(side=>{
    const left=side==='left';
    const upper=bones[side+'UpperArm'], lower=bones[side+'LowerArm'], hand=bones[side+'Hand'];
    const finger=bones[side+'MiddleProximal'];
    const across=vec(),restBasis=vrm.scene.matrix.clone();
    if(finger && bones[side+'IndexProximal'] && bones[side+'LittleProximal']){
      const forward=finger.position.clone().normalize();
      across.subVectors(bones[side+'IndexProximal'].position,bones[side+'LittleProximal'].position);
      across.addScaledVector(forward,-across.dot(forward)).normalize();
      restBasis.makeBasis(forward,across,vec().crossVectors(forward,across));
    }
    const digits=[];
    const thumb=bones[side+'ThumbMetacarpal'],thumbProx=bones[side+'ThumbProximal'];
    const indexBase=bones[side+'IndexProximal'];
    let thumbGrip=null;
    if(thumb && thumbProx && indexBase){
      const towardsIndex=thumb.worldToLocal(indexBase.getWorldPosition(vec())).normalize();
      const opposed=new T.Quaternion().setFromUnitVectors(thumbProx.position.clone().normalize(),towardsIndex);
      thumbGrip=new T.Quaternion().rotateTowards(opposed,.62);
    }
    const thumbDistal=bones[side+'ThumbDistal'],little=bones[side+'LittleProximal'];
    let thumbFold=null;
    if(thumbProx && thumbDistal && little){
      const inward=thumbProx.worldToLocal(little.getWorldPosition(vec())).normalize();
      const bend=new T.Quaternion().setFromUnitVectors(thumbDistal.position.clone().normalize(),inward);
      thumbFold=new T.Quaternion().rotateTowards(bend,1.14);
    }
    for(const [index,name] of ['Index','Middle','Ring','Little'].entries()){
      for(const joint of ['Proximal','Intermediate','Distal']){
        const node=bones[side+name+joint];
        if(node) digits.push({node,index,curl:.14+.08*index,brushCurl:.035+.048*index});
      }
    }
    const pads=[],keyPads=[],edgePads=[];
    const indexPad=vec(),indexTip=bones[side+'IndexDistal'];
    if(indexTip && indexBase){
      hand.worldToLocal(indexTip.getWorldPosition(indexPad));
      indexPad.addScaledVector(indexBase.position.clone().normalize(),height*.007);
    }
    const fingerPad=vec();
    if(finger && bones[side+'MiddleDistal']){
      hand.worldToLocal(bones[side+'MiddleDistal'].getWorldPosition(fingerPad));
      fingerPad.addScaledVector(finger.position.clone().normalize(),height*.008);
    }
    // Include the fingertips and both faces of the palm. Distal joints alone
    // end before the fingertips and can clear a seam while the skin crosses it.
    const rawContacts=new Map();
    for(const name of Object.keys(bones)){
      if(!name.startsWith(side) || !/(LowerArm|Hand|Index|Middle|Ring|Little|Thumb)/.test(name))continue;
      const raw=vrm.humanoid.getRawBoneNode(name);
      if(raw)rawContacts.set(raw,name.slice(side.length));
    }
    // Bake directional skin extrema per joint. The same small set follows
    // finger curls, carries an actual skin thickness and bounds contact cost.
    const probes=new Map();
    vrm.scene.traverse(mesh=>{
      if(!mesh.isSkinnedMesh)return;
      const g=mesh.geometry,attrs=g.attributes;
      const indexed=mesh.skeleton.bones.map(b=>rawContacts.get(b));
      if(!attrs.skinIndex || !indexed.some(Boolean))return;
      // Indexed VRM primitives often share attributes from the entire body.
      const ids=g.index?new Set(g.index.array):Array.from({length:attrs.position.count},(_,i)=>i);
      for(const id of ids){
        let edgePart=null,edgeWeight=0;
        for(let j=0;j<4;j++){
          const tag=indexed[attrs.skinIndex.getComponent(id,j)],w=attrs.skinWeight.getComponent(id,j);
          if(tag && tag!=='LowerArm' && w>edgeWeight && w>.00001){edgeWeight=w;edgePart=tag;}
        }
        if(edgePart){
          const digit=edgePart.endsWith('Distal')?edgePart.replace('Distal',''):edgePart==='Hand'?'heel':null;
          edgePads.push({mesh,id,digit});
        }
        const part=indexed[attrs.skinIndex.getX(id)];
        if(!part)continue;
        // A keycap is much narrower than a phalanx. An extremum along a
        // bind-pose axis can miss the pad directly above an angled key.
        keyPads.push({mesh,id});
        let extrema=probes.get(part);
        if(!extrema)probes.set(part,extrema=Array(6));
        mesh.getVertexPosition(id,sample).applyMatrix4(mesh.matrixWorld);
        const scores=[sample.x,-sample.x,sample.y,-sample.y,sample.z,-sample.z];
        for(let i=0;i<6;i++)if(!extrema[i] || scores[i]>extrema[i].value){
          extrema[i]={mesh,id,value:scores[i]};
        }
      }
    });
    const used=new Map();
    for(const [part,extrema] of probes){
      for(const probe of extrema){
        let seen=used.get(probe.mesh);
        if(!seen)used.set(probe.mesh,seen=new Set());
        if(seen.has(probe.id))continue;
        seen.add(probe.id);
        const p={mesh:probe.mesh,id:probe.id,p:vec()};
        if(part!=='LowerArm')pads.push(p);
      }
    }
    const tips=Object.entries(bones).filter(([name])=>name.startsWith(side) && /Hand$|Proximal$|Intermediate$|Distal$/.test(name)).map(([,node])=>node);
    const palmPad=finger?hand.worldToLocal(finger.getWorldPosition(vec())).multiplyScalar(.80):vec();
    return {pads,keyPads,edgePads,tips,fingerPad,palmPad,indexPad,thumb,thumbGrip,thumbProx,thumbFold,thoughtRest:new T.Quaternion(),holdingThought:false,freePalm:false,sign:left?1:-1,upper,lower,hand,upperAxis:lower.position.clone().normalize(),
      lowerAxis:hand.position.clone().normalize(),palmBasis:across.lengthSq()>.5?new T.Quaternion().setFromRotationMatrix(restBasis).invert():null,
      upperLen:position(upper,vec()).distanceTo(position(lower,vec())),
      lowerLen:position(lower,vec()).distanceTo(position(hand,vec())),digits};
  });

  function aim(bone,axis,from,to,weight) {
    local.subVectors(to,from).normalize().applyQuaternion(vrm.scene.quaternion);
    bone.parent.getWorldQuaternion(inverse).invert();
    local.applyQuaternion(inverse);
    rotation.setFromUnitVectors(axis,local);
    bone.quaternion.slerp(rotation,weight);
  }

  function restElbow(arm,seated,restPalm=0){
    // The upper hand reaches across the lap. Give its elbow room beside the
    // ribs, including when cloth contact lifts the wrist a second time.
    const acrossLap=arm.sign>0;
    pole.set(arm.sign*(.64+(acrossLap?.42:-.18)*seated-.36*restPalm),
      -.68,-.94+(acrossLap?.99:.34)*seated);
  }

  function reach(arm,weight,level=0) {
    position(arm.upper,shoulder);
    line.subVectors(wrist,shoulder);
    const length=Math.max(.0001,line.length());
    line.multiplyScalar(1/length);
    const reach=Math.max(.0001,Math.abs(arm.upperLen-arm.lowerLen)+.0001,Math.min(length,(arm.upperLen+arm.lowerLen)*.995));
    const along=(arm.upperLen**2-arm.lowerLen**2+reach**2)/(2*reach);
    const bend=Math.sqrt(Math.max(0,arm.upperLen**2-along**2));
    pole.addScaledVector(line,-pole.dot(line)).normalize();
    elbow.copy(shoulder).addScaledVector(line,along);
    if(level>0 && bend>.0001){
      // Put the elbow on the horizontal circle through the wrist. The palm
      // can then face the surface without bending sharply at the wrist.
      const vertical=lapDirection.set(0,1,0).addScaledVector(line,-line.y);
      const verticalSpan=vertical.length();
      if(verticalSpan>.001){
        vertical.multiplyScalar(1/verticalSpan);
        const y=Math.max(-.96,Math.min(.96,(wrist.y-elbow.y)/(bend*verticalSpan)));
        const lateral=restFingers.copy(pole).addScaledVector(vertical,-pole.dot(vertical));
        if(lateral.lengthSq()>.0001){
          lateral.normalize().multiplyScalar(Math.sqrt(1-y*y)).addScaledVector(vertical,y);
          pole.lerp(lateral,level).normalize();
        }
      }
    }
    elbow.addScaledVector(pole,bend);
    aim(arm.upper,arm.upperAxis,shoulder,elbow,weight);
    position(arm.lower,current);
    aim(arm.lower,arm.lowerAxis,current,wrist,weight);
  }

  const palmFrame=vrm.scene.matrix.clone(), across=vec(), normal=vec(), up=new T.Vector3(0,1,0);
  function orientPalm(arm,facing,thumb,out){
    across.copy(thumb).addScaledVector(facing,-thumb.dot(facing)).normalize();
    palmFrame.makeBasis(facing,across,normal.crossVectors(facing,across));
    return out.setFromRotationMatrix(palmFrame).multiply(arm.palmBasis);
  }
  const lapDirection=vec();
  const lapRotation=new T.Quaternion(),braceRotation=new T.Quaternion(),thoughtRotation=new T.Quaternion();
  function palm(arm,facing,thumb,weight,brush,lapWeight,brace,thoughtHand=null,thoughtWeight=0){
    orientPalm(arm,facing,thumb,rotation);
    if(brush)rotation.slerp(brushRotation,brush);
    if(lapWeight){
      lapDirection.copy(facing);lapDirection.y=-.12;
      facing.set(arm.sign>0?-.94:.48,-.10,arm.sign>0?.34:.88).lerp(lapDirection,.42).normalize();
      thumb.crossVectors(facing,up).multiplyScalar(arm.sign);
      rotation.slerp(orientPalm(arm,facing,thumb,lapRotation),lapWeight);
    }
    if(brace && arm.sign<0){
      facing.set(-.34,-.10,.93).normalize();
      thumb.set(.92,0,.34);
      rotation.slerp(orientPalm(arm,facing,thumb,braceRotation),brace);
    }
    if(thoughtHand)rotation.copy(arm.thoughtRest).slerp(orientPalm(arm,thoughtHand.facing,thoughtHand.thumb,thoughtRotation),thoughtWeight);
    rotation.premultiply(vrm.scene.quaternion);
    arm.hand.parent.getWorldQuaternion(inverse).invert();
    rotation.premultiply(inverse);
    if(arm.edgeLimit){
      neutralWrist.identity().rotateTowards(rotation,arm.edgeLimit);
      rotation.copy(neutralWrist);
    }
    arm.hand.quaternion.slerp(rotation,weight);
  }

  const restFingers=vec();
  const neutralWrist=new T.Quaternion(),edgeTarget=vec();
  function relaxedFingers(arm){
    position(arm.hand,fingerDirection).sub(position(arm.lower,current)).normalize();
    fingerDirection.y-=.075;
    fingerDirection.normalize();
    // In the standing silhouette the fingers fan gently away from the hem.
    // Keep this target after cloth clearance has repositioned the elbow.
    if(arm.restPalm){
      restFingers.set(arm.sign*.62,-.79,.06).normalize();
      fingerDirection.lerp(restFingers,arm.restPalm).normalize();
    }
    pole.set(-arm.sign*.25,.10,1).normalize();
    if(Math.abs(fingerDirection.dot(pole))>.95)pole.set(-arm.sign,0,.2);
  }

  const smooth=x=>{x=Math.max(0,Math.min(1,x));return x*x*(3-2*x);};
  const gesture=(t,a,b,c,d)=>smooth((t-a)/(b-a))*(1-smooth((t-c)/(d-c)));
  const brushRotation=new T.Quaternion(),headRotation=new T.Quaternion();
  const tipTarget=vec(),brushWrist=vec(),brushPole=vec(),brushFingers=vec(),brushThumb=vec();
  const cursor={strength:0,x:0,y:0,side:1,recoil:0};
  function pointerPlay(weight,x,y,side,recoil=0){
    cursor.strength=Math.min(1,Math.max(0,Number(weight)||0));
    cursor.x=Math.min(1,Math.max(-1,Number(x)||0));
    cursor.y=Math.min(1,Math.max(-1,Number(y)||0));
    cursor.side=side || (cursor.x<0?-1:1);
    cursor.recoil=recoil;
  }
  const clapFingers=vec(),clapThumb=vec(),clapRotation=new T.Quaternion();
  function pose(mode,seated,walkBlend,phase,dt,action,brace,plane,idleHairTime,elapsed,fold,laugh,workFrame,direction=1,viewHalf=Infinity,clap=0,clapClose=0,relief=0,surprise=0,joy=0,joyBeat=0,curious=0,slip=0) {
    const idle=mode==='still' || mode==='arrive' || mode==='settle' || mode==='rise' || mode==='warp_in' || mode==='warp_out',walk=mode==='walk';
    const weight=1-Math.exp(-dt*15);
    for(const arm of armData){
      const s=arm.sign;
      // The free hand gets above the approaching knee before the skirt folds.
      const workHand=workFrame && (s>0?workFrame.left:workFrame.right);
      const thoughtful=workFrame?.kind==='think' && (s>0?'left':'right')===workFrame.thoughtSide;
      if(thoughtful && !arm.holdingThought){
        arm.hand.getWorldQuaternion(arm.thoughtRest);
        arm.thoughtRest.premultiply(inverse.copy(vrm.scene.quaternion).invert());
      }
      arm.holdingThought=thoughtful;
      const gripWeight=workHand?workFrame.weight*workHand.weight:0;
      // The other hand keeps typing. A hand supporting a prop stays on its grip.
      const canGesture=workFrame?.kind==='code'?s<0:!gripWeight;
      const point=s<0 && canGesture?curious:0;
      const forehead=s<0 && canGesture?slip:0;
      const total=surprise+joy+point+forehead;
      const expressive=canGesture?Math.min(1,total)*(s<0?1-brace:1):0;
      const happy=total?joy/total:0;
      const lift=total?point/total:0,shy=total?forehead/total:0;
      arm.edgeLimit=mode==='peek'?.38:0;
      const peek=mode==='peek' && s===Math.sign(direction)?smooth(action/.26):0;
      const freeToPlay=(mode==='still'||mode==='sit') && !gripWeight && !brace && !fold && !laugh;
      const availableSide=workFrame && ((s>0?workFrame.right:workFrame.left).weight>.05);
      const play=freeToPlay && (availableSide || cursor.side===s)?cursor.strength:0;
      const reachCue=Math.max(peek,play);
      arm.occupied=Math.max(gripWeight,play,clap,expressive);
      const lapWeight=s>0?Math.max(seated,brace):seated;
      position(arm.upper,shoulder);
      const brushTime=mode==='arrive'?action:mode==='still'?idleHairTime+1.36:-Infinity;
      const brush=s>0 && arm.palmBasis?gesture(brushTime,1.36,2.14,2.72,3.55):0;
      // Tuck the lower forearm first; the other forearm settles above it.
      const crossed=s<0?fold:smooth(fold);
      const belly=s>0?laugh*(1-crossed):0;
      const acrossBody=Math.max(crossed,belly);
      arm.crossed=Math.max(acrossBody,gripWeight,play,clap,expressive);
      arm.restPalm=walk||mode==='peek'?0:1-Math.max(lapWeight,brace,brush,acrossBody,gripWeight);
      if(brush){
        const stroke=smooth((brushTime-2.06)/.70);
        tipTarget.lerpVectors(lock[0],lock[1],stroke);
        tipTarget.x+=height*.003;
        vrm.scene.worldToLocal(bones.head.localToWorld(tipTarget));
        bones.head.getWorldQuaternion(headRotation);
        headRotation.premultiply(inverse.copy(vrm.scene.quaternion).invert());
        brushFingers.set(-.29,.79,-.67-.32*stroke).normalize().applyQuaternion(headRotation);
        brushThumb.set(-.14,-.12,-1).normalize().applyQuaternion(headRotation);
        orientPalm(arm,brushFingers,brushThumb,brushRotation);
        brushWrist.copy(tipTarget).sub(goal.copy(arm.fingerPad).applyQuaternion(brushRotation));
      }
      // The leading hand stays in front of the skirt; the trailing hand
      // swings wide of its side. Keep the elbow relaxed throughout the stride.
      if(walk){
        const swing=-s*Math.cos((phase-.035)*2*Math.PI)*walkBlend;
        const length=arm.upperLen+arm.lowerLen;
        wrist.set(s*.18,-1,.075+.31*swing).normalize()
          .multiplyScalar(length*(.965-.022*swing)).add(shoulder);
        pole.set(s*.33,-.46,-.89);
      }else{
        const sway=Math.sin(elapsed*1.35+s*.32), breath=Math.sin(elapsed*1.05);
        // Start and finish the right pointing arc just clear of the skirt.
        // Offset the direction before normalizing so the elbow keeps its bend.
        const hemClearance=workFrame?.kind==='computer' && s<0
          ? .10*workFrame.weight*(1-seated) : 0;
        wrist.set(s*(.29+.014*breath+hemClearance),-1,.15+.052*sway*s+hemClearance).normalize()
          .multiplyScalar((arm.upperLen+arm.lowerLen)*.982).add(shoulder);
        // Plant the right hand first; bring the left across its back.
        // Leave room ahead of each wrist for the palm and fingertips.
        position(bones.leftLowerLeg,goal);
        goal.x+=(s>0?.036:-.043)*height;
        goal.y+=(s>0?.059:.043)*height;
        goal.z-=(s>0?.010:.071)*height;
        if(s>0 && brace>0){
          position(bones.hips,current);
          goal.y=Math.max(goal.y,current.y+height*(.13-.08*seated));
        }
        wrist.lerp(goal,lapWeight);
        if(belly){
          position(bones.chest || bones.spine,goal);
          goal.x+=height*.035;goal.y-=height*.045;goal.z+=height*.152;
          wrist.lerp(goal,belly);
        }
        if(crossed){
          position(bones.chest || bones.spine,goal);
          goal.x-=s*.040*height;
          goal.y+=(s>0?.047:.018)*height;
          goal.z+=(s>0?.157:.129)*height;
          wrist.lerp(goal,crossed);
        }
        if(mode==='arrive' && s<0){
          // The free hand gathers the near side of the skirt, then releases
          // before it is needed to support the sitting transition.
          const gather=gesture(action,.53,1.48,2.38,3.10);
          position(bones.hips,goal);
          goal.x-=height*.115;
          goal.y+=height*.023;
          goal.z+=height*.085;
          wrist.lerp(goal,gather*.85);
        }
        if(brush){
          wrist.lerp(brushWrist,brush);
          // Lift alongside the face with clearance on the way in and out.
          const arc=Math.sin(Math.PI*brush);
          wrist.x+=height*(mode==='still'?.15:.088)*arc;
          if(mode==='arrive'){
            wrist.z+=height*.065*arc;
            if(brushTime>2.72)wrist.x-=height*.072*arc;
          }
        }
        if(brace && s<0){
          goal.set(Math.min(shoulder.x-height*.035,-height*.150),plane+height*.016,shoulder.z+height*.016);
          wrist.lerp(goal,brace);
        }
        restElbow(arm,seated,arm.restPalm);
        
        if(crossed)pole.lerp(goal.set(s*.50,-.92,.36),crossed);
        if(brush){
          if(mode==='arrive')brushPole.set(.62,-.90,.20);
          else brushPole.set(.18,-1,.61);
          pole.lerp(brushPole,brush);
        }
        if(reachCue){
          position(bones.head,goal);
          goal.x+=height*(peek?s*.20:s*(.13+.045*Math.max(0,s*cursor.x)+.035*cursor.recoil));
          goal.y+=height*(peek?-.075:-.048+cursor.y*.055+.030*cursor.recoil);
          goal.z+=height*(peek?.105:.16-.065*cursor.recoil);
          if(peek){
            // Reserve room for the entire hand past its wrist at either canvas edge.
            vrm.scene.localToWorld(goal);
            const limit=viewHalf-Math.max(arm.fingerPad.length(),height*.093)-height*.012;
            goal.x=s*Math.min(s*goal.x,limit);
            vrm.scene.worldToLocal(goal);
          }
          wrist.lerp(goal,reachCue);
          pole.lerp(goal.set(s*.68,-.72,.09),reachCue);
        }
        if(clap){
          position(bones.chest||bones.spine,goal);
          goal.x+=s*height*(.10-.095*clapClose);
          goal.y+=height*.051;
          goal.z+=height*.16;
          clapFingers.set(s*.08,.92,.38).normalize();
          clapThumb.set(0,.38,-.92).normalize();
          if(arm.palmBasis){
            orientPalm(arm,clapFingers,clapThumb,clapRotation);
            goal.sub(current.copy(arm.palmPad).applyQuaternion(clapRotation));
          }
          wrist.lerp(goal,clap);
          pole.lerp(goal.set(s*.79,-.67,-.23),clap);
        }
      }
      if(gripWeight){
        goal.copy(workHand.wrist);
        if((workHand.pad || workHand.indexPad) && arm.palmBasis){
          orientPalm(arm,workHand.facing,workHand.thumb,rotation);
          goal.addScaledVector(current.copy(arm.palmPad).applyQuaternion(rotation),-workHand.pad);
          if(workHand.indexPad)goal.addScaledVector(current.copy(arm.indexPad).applyQuaternion(rotation),-workHand.indexPad);
        }
        wrist.lerp(goal,gripWeight);
        if(thoughtful)wrist.z+=height*.042*Math.sin(Math.PI*gripWeight);
        if(workFrame.keyboard)goal.set(s*.66,-.48,-.72);
        else goal.set(s*.58,-.88,-.36);
        pole.lerp(goal,gripWeight);
      }
      if(expressive){
        // Surprise opens both palms beside the shoulders. Joy lifts one loose
        // fist, draws it down once, and leaves the other forearm low.
        const high=s<0;
        goal.copy(shoulder);
        goal.x+=s*height*(.089+happy*(high?-.030:-.044));
        goal.y+=height*(-.014+happy*(high?.09-.052*joyBeat:-.153));
        goal.z+=height*(.119+happy*(high?-.022:.006));
        if(lift){
          current.copy(shoulder).addScaledVector(tipTarget.set(s*.078,.110,.098),height);
          goal.lerp(current,lift);
        }
        if(shy){
          // Come up outside the glass, then arc in toward the hairline.
          position(bones.head,current);
          current.x+=s*height*(.062+.064*Math.sin(Math.PI*expressive));
          current.y+=height*.068;
          current.z+=height*.113;
          goal.lerp(current,shy);
        }
        wrist.lerp(goal,expressive);
        pole.lerp(goal.set(s*(.75-.25*happy),-.84,-.35),expressive);
      }
      // The animated grip already eases into place. Keep a planted palm
      // attached to the moving prop even on a slow rendering frame.
      reach(arm,dt===0?1:weight+(1-weight)*Math.max(gripWeight,clap));
      // Flatten the palms over the lap; give the fingers a small progressive curl at rest.
      arm.freePalm=!expressive && !reachCue && !gripWeight && !clap && !acrossBody && !brush && !lapWeight && !brace;
      arm.frontRest=arm.freePalm && !walk;
      if(arm.palmBasis){
        relaxedFingers(arm);
        if(acrossBody){
          fingerDirection.lerp(goal.set(-s,.22,-.45).normalize(),acrossBody).normalize();
          pole.lerp(current.set(0,.70,-.71),acrossBody).normalize();
        }
        if(reachCue){
          fingerDirection.lerp(goal.set(s*(peek?.48:.14),peek?.82:.94,peek?.31:.11).normalize(),reachCue).normalize();
          pole.lerp(current.set(-s,.15,peek?.25:.035),reachCue).normalize();
        }
        if(clap){
          fingerDirection.lerp(clapFingers,clap).normalize();
          pole.lerp(clapThumb,clap).normalize();
        }
        if(gripWeight && !thoughtful){
          fingerDirection.lerp(workHand.facing,gripWeight).normalize();
          pole.lerp(workHand.thumb,gripWeight).normalize();
        }
        if(expressive){
          const high=s<0;
          fingerDirection.lerp(goal.set(s*(.19-.26*happy),.90-happy*(high?.10:.56),.34+.42*happy).normalize(),expressive).normalize();
          pole.lerp(current.set(-s,.06,.22+.38*happy).normalize(),expressive).normalize();
          if(lift)fingerDirection.lerp(goal.set(-s*.06,.99,.09).normalize(),lift*expressive).normalize();
          if(shy){
            fingerDirection.lerp(goal.set(-s*.86,.42,-.30).normalize(),shy*expressive).normalize();
            pole.lerp(current.set(-s*.37,-.9,.08).normalize(),shy*expressive).normalize();
          }
        }
        palm(arm,fingerDirection,pole,dt===0?1:weight+(1-weight)*Math.max(gripWeight,clap),brush*(1-gripWeight)*(1-clap)*(1-expressive),lapWeight*(1-expressive)*(1-acrossBody)*(1-reachCue)*(1-clap)*(thoughtful?1:1-gripWeight),brace,thoughtful?workHand:null,gripWeight);
      }else arm.hand.quaternion.rotateTowards(identity,dt*4);
      if(arm.thumbGrip){
        const grasp=gripWeight?gripWeight*Math.min(1,workHand.curl*2.7):mode==='peek'?.30:0;
        rotation.copy(identity).slerp(arm.thumbGrip,grasp);
        arm.thumb.quaternion.slerp(rotation,dt===0?1:weight);
      }
      if(arm.thumbFold){
        rotation.copy(identity).slerp(arm.thumbFold,(workHand?.fist||0)*gripWeight);
        arm.thumbProx.quaternion.slerp(rotation,dt===0?1:weight);
      }
      for(const {node,index,curl,brushCurl} of arm.digits){
        const restingCurl=idle?curl*(.26+.74*lapWeight):curl;
        const angle=-s*(restingCurl*(1-.78*seated)*(1-brush)+brushCurl*brush+.26*crossed);
        const fingerCurl=gripWeight?(workHand.curl+(index===0?.35*workHand.tap:0)+(index===1?.60*workHand.snap:0))*(index===0?1-workHand.point:1):0;
        const gripAngle=angle*(1-play)*(1-gripWeight)*(1-clap)*(1-.9*relief)-s*fingerCurl*gripWeight;
        const targetAngle=gripAngle*(1-expressive)-s*expressive*(happy*(s<0?.93:.31)+(index===0?0:lift*1.06)+shy*.10);
        node.rotation.z+=(targetAngle-node.rotation.z)*(dt===0?1:weight);
      }
    }
  }

  const palmRotation=new T.Quaternion(), inverseWorld=vrm.scene.matrix.clone();
  const lowerSamples=[];
  function sampleLowerHand(arm){
    lowerSamples.length=0;
    for(const {mesh,id,p} of arm.pads){
      mesh.getVertexPosition(id,p).applyMatrix4(mesh.matrixWorld).applyMatrix4(inverseWorld);
      lowerSamples.push(p);
    }
  }
  function lowerHandTop(p){
    let top=-Infinity;
    const r=height*.009;
    for(const q of lowerSamples){
      const dx=q.x-p.x,dz=q.z-p.z,rr=r*r-dx*dx-dz*dz;
      if(rr>0)top=Math.max(top,q.y+.20*Math.sqrt(rr));
    }
    return top;
  }
  function contact(cloth,seated,brace,plane,resting){
    inverseWorld.copy(vrm.scene.matrixWorld).invert();
    // The left hand rests on the right only while the latter is on the lap.
    // A hand lifted to the face must not become a support surface for the other arm.
    const stacked=smooth((seated-.55)/.4)*(1-smooth(armData[0].crossed/.35));
    for(const arm of armData){
      // Occupied hands have one final target (book, keycap or face).
      if(arm.occupied>.94)continue;
      if(stacked && arm.sign>0)sampleLowerHand(armData[0]);
      const supporting=brace>.72 && arm.sign<0;
      const lap=(seated>.60 || (arm.sign>0 && brace>.25)) && !supporting;
      if(cloth.enabled===false && !supporting && !lap)continue;
      const behind=resting && !lap && position(arm.hand,current).z < -height*.055;
      const axis=behind || arm.frontRest?'z':lap?'y':'x';
      const sign=behind?-1:lap || arm.frontRest?1:arm.sign;
      const margin=height*(lap?.0005:.004);
      if(lap && cloth.enabled===false)position(bones.leftLowerLeg,goal);
      const kneeX=goal.x,kneeY=goal.y,kneeZ=goal.z,kneeR=height*.041;
      function clearance(p){
        let clothGap=cloth.surface(p,axis,sign)-sign*p[axis]+margin;
        if(lap && cloth.enabled===false){
          const dx=p.x-kneeX,dz=p.z-kneeZ,rr=kneeR*kneeR-dx*dx-dz*dz;
          if(rr>0)clothGap=Math.max(clothGap,kneeY+Math.sqrt(rr)-p.y+margin);
        }
        if(!stacked || !lap || arm.sign<0)return clothGap;
        const handTop=lowerHandTop(p);
        if(!Number.isFinite(handTop))return clothGap;
        const gap=handTop-p.y;
        const contact=stacked*(1-smooth((gap/height-.018)/.037));
        return contact?Math.max(clothGap,(gap+margin)*contact-(1-contact)*height*.05):clothGap;
      }
      for(let pass=0;pass<4;pass++){
        let correction=-Infinity, floorLift=0;
        for(const {mesh,id} of arm.pads){
          mesh.getVertexPosition(id,current).applyMatrix4(mesh.matrixWorld).applyMatrix4(inverseWorld);
          correction=Math.max(correction,clearance(current));
          if(supporting)floorLift=Math.max(floorLift,plane+height*.001-current.y);
        }
        if(!arm.pads.length){
          for(const joint of arm.tips)correction=Math.max(correction,clearance(position(joint,current)));
        }
        if(!Number.isFinite(correction))correction=0;
        if(arm.crossed || !lap || pass>0 || brace>.1 || seated<.96)correction=Math.max(0,correction);
        if(Math.abs(correction)<.0008 && floorLift<.0008)break;
        position(arm.hand,wrist);
        // Keep the palm orientation as the elbow and shoulder compensate.
        arm.hand.getWorldQuaternion(palmRotation);
        wrist.y+=floorLift;
        wrist[axis]+=sign*Math.max(-height*.018,Math.min(height*.07,correction));
        restElbow(arm,seated);
        reach(arm,1);
        arm.hand.parent.getWorldQuaternion(inverse).invert();
        arm.hand.quaternion.copy(inverse).multiply(palmRotation);
        if(arm.freePalm && arm.palmBasis){
          relaxedFingers(arm);palm(arm,fingerDirection,pole,1,0,0,0);
        }
        vrm.humanoid.update();
        vrm.scene.updateMatrixWorld(true);
      }
    }

  }
  const toBoard=vrm.scene.matrix.clone(), skinToBoard=toBoard.clone(), keyNormal=vec();
  function keyboardContact(board,brace=0){
    board.updateWorldMatrix(true,false);
    toBoard.copy(board.matrixWorld).invert();
    // Express one board-local unit along its key normal in character space,
    // including the compact rig scale and the mirrored portal orientation.
    vrm.scene.worldToLocal(board.localToWorld(keyNormal.set(0,0,1)));
    keyNormal.sub(vrm.scene.worldToLocal(board.getWorldPosition(current)));
    for(const [hand,arm] of armData.entries()){
      if(arm.sign<0 && brace>.02)continue;
      for(let pass=0;pass<4;pass++){
        board.userData.startContact(hand);
        let lowest=Infinity,previousMesh=null;
        function sample(p){
          if(Math.abs(p.x)<.110 && Math.abs(p.y)<.052)lowest=Math.min(lowest,board.userData.touchKey(hand,p));
        }
        for(const {mesh,id} of arm.keyPads){
          if(previousMesh!==mesh){
            skinToBoard.multiplyMatrices(toBoard,mesh.matrixWorld);
            previousMesh=mesh;
          }
          sample(mesh.getVertexPosition(id,current).applyMatrix4(skinToBoard));
        }
        if(!arm.keyPads.length){
          for(const node of arm.tips)sample(node.getWorldPosition(current).applyMatrix4(toBoard));
        }
        // Follow the local surface, including the key under the fingertip.
        if(lowest>=.0007)break;
        position(arm.hand,wrist).addScaledVector(keyNormal,.0011-lowest);
        arm.hand.getWorldQuaternion(palmRotation);
        pole.set(arm.sign*.66,-.48,-.72);
        reach(arm,1);
        arm.hand.parent.getWorldQuaternion(inverse).invert();
        arm.hand.quaternion.copy(inverse).multiply(palmRotation);
        vrm.humanoid.update();
        vrm.scene.updateMatrixWorld(true);
      }
    }
    board.userData.updateKeys();
  }
  const edgeRotation=new T.Quaternion(),planeRotation=new T.Quaternion(),upWorld=new T.Vector3(0,1,0);
  const edgePalm=vec(),edgeIndex=vec(),edgeMiddle=vec(),edgeRing=vec(),edgeTip=vec(),edgeNormal=vec(),edgeWrist=vec();
  const edgeBasis={heel:edgePalm,Index:edgeIndex,Middle:edgeMiddle,Ring:edgeRing};
  function scanPalm(arm){
    let low=Infinity;
    for(const p of Object.values(edgeBasis))p.y=Infinity;
    for(const {mesh,id,digit} of arm.edgePads){
      mesh.getVertexPosition(id,current).applyMatrix4(mesh.matrixWorld);
      low=Math.min(low,current.y);
      const pad=edgeBasis[digit];
      if(pad && current.y<pad.y)pad.copy(current);
    }
    if(!Number.isFinite(low)){
      for(const b of arm.tips)low=Math.min(low,b.getWorldPosition(current).y);
    }
    return low;
  }
  function resetLedge(){
    for(const arm of armData){arm.ledgeOffset=null;arm.padOffset=null;}
  }
  function waveGoodbye(direction,age,viewHalf){
    const arm=armData.find(a=>a.sign===direction);
    if(!arm)return;
    const weight=gesture(age,0,.26,.87,1.20);
    if(weight<=0)return;
    const swing=Math.sin((age-.26)*12)*weight;
    position(bones.head,wrist);
    wrist.x+=direction*height*(.135+.025*swing);
    wrist.y-=height*.045;
    wrist.z+=height*.105;
    vrm.scene.localToWorld(wrist);
    const limit=Math.max(0,viewHalf-height*.10);
    wrist.x=Math.max(-limit,Math.min(limit,wrist.x));
    vrm.scene.worldToLocal(wrist);
    pole.set(direction*.80,-.65,-.18);
    reach(arm,weight);
    if(arm.palmBasis){
      fingerDirection.set(direction*(.18+.32*swing),.94,.16).normalize();
      pole.set(-direction,.08,.17).normalize();
      arm.edgeLimit=0;
      palm(arm,fingerDirection,pole,weight,0,0,0);
    }
    for(const {node} of arm.digits)node.rotation.z*=1-weight*.86;
  }
  function ledgeContact(planeY,pixel,columnX,mode,flight,direction,release){
    const leaving=mode==='vault',holding=mode==='peek_hold';
    for(const arm of armData){
      const leading=arm.sign===Math.sign(direction);
      const approach=holding||leaving?1:smooth((flight-(leading?.62:.72))/(leading?.29:.23));
      const weight=leaving?release:approach;
      if(weight<=.001)continue;
      vrm.scene.updateMatrixWorld(true);
      arm.hand.getWorldPosition(edgeWrist);
      if(arm.ledgeOffset!=null && columnX!==null){
        edgeWrist.x+=weight*(columnX+arm.ledgeOffset-edgeWrist.x);
      }
      wrist.copy(vrm.scene.worldToLocal(edgeWrist));
      pole.set(arm.sign*.56,-.44,-.90);
      reach(arm,1,weight);
      if(arm.palmBasis){
        // Keep the flat hand pointing along the load-bearing forearm, including
        // the second hand when the body has moved across its planted wrist.
        position(arm.hand,fingerDirection).sub(position(arm.lower,current));
        fingerDirection.y=0;
        if(fingerDirection.lengthSq()>.00001){
          fingerDirection.normalize();
          pole.crossVectors(fingerDirection,up).multiplyScalar(arm.sign);
          orientPalm(arm,fingerDirection,pole,rotation);
          rotation.premultiply(vrm.scene.quaternion);
          arm.hand.parent.getWorldQuaternion(inverse).invert();
          arm.hand.quaternion.slerp(rotation.premultiply(inverse),weight);
        }
      }
      vrm.humanoid.update();vrm.scene.updateMatrixWorld(true);
      let low=scanPalm(arm);
      if(!Number.isFinite(low))continue;
      // Use the underside of the actual skinned hand. Flatten the triangle
      // between the palm heel and two distal pads before planting the hand.
      if([edgePalm,edgeIndex,edgeRing].every(p=>Number.isFinite(p.y))){
        edgeNormal.crossVectors(current.subVectors(edgeIndex,edgePalm),goal.subVectors(edgeRing,edgePalm));
        if(edgeNormal.lengthSq()>1e-12){
          edgeNormal.normalize();
          if(edgeNormal.y<0)edgeNormal.negate();
          planeRotation.setFromUnitVectors(edgeNormal,upWorld);
          rotation.identity().slerp(planeRotation,weight);
          arm.hand.getWorldQuaternion(edgeRotation).premultiply(rotation);
          arm.hand.parent.getWorldQuaternion(inverse).invert();
          arm.hand.quaternion.copy(inverse).multiply(edgeRotation);
          vrm.humanoid.update();vrm.scene.updateMatrixWorld(true);
          low=scanPalm(arm);
        }
      }
      if([edgeIndex,edgeMiddle,edgeRing].every(p=>Number.isFinite(p.y))){
        const highestPad=Math.max(edgeIndex.y,edgeMiddle.y,edgeRing.y);
        if(highestPad-low>pixel*.35){
          const wristPoint=arm.hand.getWorldPosition(edgeWrist);
          edgeTip.copy(edgeMiddle).sub(wristPoint);edgeTip.y=0;
          const span=edgeTip.length();
          if(span>height*.015){
            edgeNormal.crossVectors(upWorld,edgeTip.normalize());
            const pitch=Math.min(.21,Math.atan2(highestPad-low+pixel*.65,span)*1.5)*weight;
            rotation.setFromAxisAngle(edgeNormal,pitch);
            arm.hand.getWorldQuaternion(edgeRotation).premultiply(rotation);
            arm.hand.parent.getWorldQuaternion(inverse).invert();
            arm.hand.quaternion.copy(inverse).multiply(edgeRotation);
            vrm.humanoid.update();vrm.scene.updateMatrixWorld(true);
            low=scanPalm(arm);
          }
        }
      }
      // Anchor the loaded pad itself when the body starts pushing off.
      let dx=0;
      if(columnX!==null && Number.isFinite(edgeMiddle.y)){
        const padX=edgeMiddle.x-columnX;
        const overShelf=padX*direction;
        if(arm.padOffset==null && weight>.995 && (overShelf>=height*(leading?.108:.094) ||
           (holding||leaving) && overShelf>0)){
          arm.padOffset=padX;
          arm.ledgeOffset=arm.hand.getWorldPosition(edgeWrist).x-columnX;
        }
        if(arm.padOffset!=null)dx=(arm.padOffset-padX)*weight;
      }
      const dy=(planeY+.85*pixel-low)*weight;
      if(Math.abs(dx)+Math.abs(dy)<pixel*.055)continue;
      arm.hand.getWorldPosition(edgeWrist);edgeWrist.y+=dy;edgeWrist.x+=dx;
      wrist.copy(vrm.scene.worldToLocal(edgeWrist));
      arm.hand.getWorldQuaternion(edgeRotation);
      pole.set(arm.sign*.56,-.44,-.90);
      reach(arm,1,weight);
      arm.hand.parent.getWorldQuaternion(inverse).invert();
      arm.hand.quaternion.copy(inverse).multiply(edgeRotation);
      vrm.humanoid.update();vrm.scene.updateMatrixWorld(true);
    }
  }
  function recline(direction,weight,hipPlane){
    for(const arm of armData){
      position(arm.upper,shoulder);
      if(arm.sign===-direction){
        // Place the elbow on the sill, then fold the forearm up to the cheek.
        // Solve the upper arm at its measured length to preserve elbow contact.
        const dy=Math.max(-arm.upperLen*.96,Math.min(0,hipPlane+height*.017-shoulder.y));
        const horizontal=Math.sqrt(arm.upperLen**2-dy**2);
        elbow.set(-direction*horizontal*.94,dy,horizontal*.3412).add(shoulder);
        aim(arm.upper,arm.upperAxis,shoulder,elbow,weight);
        position(arm.lower,current);
        position(bones.head,wrist);
        wrist.x-=direction*height*.035;
        wrist.y-=height*.018;
        wrist.z+=height*.044;
        aim(arm.lower,arm.lowerAxis,current,wrist,weight);
      }else{
        position(bones.hips,wrist);
        wrist.x+=direction*height*.085;
        wrist.y+=height*.045;
        wrist.z+=height*.094;
        pole.set(direction*.8,-.25,.44);
        reach(arm,weight);
      }
      arm.edgeLimit=0;
      arm.restPalm=0;
      if(arm.palmBasis){
        relaxedFingers(arm);
        palm(arm,fingerDirection,pole,weight,0,0,0);
      }
    }
  }
  function jump(dt,prepare,flight,apex,landing,grip,edgeHeight,direction=1,atEdge=false,holding=false,leaving=false){
    const blend=1-Math.exp(-dt*20);
    const rise=smooth(flight/apex),fall=smooth((flight-apex)/(1-apex));
    const absorb=smooth((flight-.80)/.20),recover=smooth(landing);
    for(const arm of armData){
      const s=arm.sign,length=arm.upperLen+arm.lowerLen;
      const leading=s===Math.sign(direction);
      const gripHand=leading?smooth(grip/.80):smooth((grip-.17)/.83);
      arm.edgeLimit=atEdge && (!leaving || grip>.01)?.38:0;
      arm.occupied=gripHand;
      position(arm.upper,shoulder);
      // Counter-swing on takeoff, then open the arms for balance on descent.
      wrist.set(s*.20,-1,.17-.75*prepare);
      wrist.lerp(goal.set(s*.40,s>0?.12:-.14,s>0?.90:.68),rise);
      wrist.lerp(goal.set(s*.79,s>0?.22:.07,s>0?.55:-.50),fall);
      wrist.lerp(goal.set(s*.43,-.62,.65),absorb);
      wrist.lerp(goal.set(s*.19,-1,.17),recover);
      wrist.normalize().multiplyScalar(length*(.94-.08*rise*(1-fall))).add(shoulder);
      goal.set(s*.076*height,edgeHeight+.011*height,.14*height);
      if(atEdge){
        // Raise the wrist on the source monitor before reaching over the lip.
        const lift=leaving?grip:holding?1:smooth((prepare*.22+flight)/.66);
        const over=holding||leaving?1:smooth((flight-(leading?.39:.49))/.35);
        const settle=holding||leaving?1:smooth((flight-.58)/.30);
        edgeTarget.set(s*.035*height,edgeHeight+height*.087,-height*.064);
        goal.set(s*.079*height,edgeHeight+height*(.066-.054*settle),height*(leading?.16:.125));
        edgeTarget.lerp(goal,over);
        wrist.lerp(edgeTarget,lift);
        pole.set(s*.52,-.65,-.76).lerp(goal.set(s*.56,-.44,-.90),leaving?grip:1);
      }else{
        wrist.lerp(goal,gripHand);
        pole.set(s*.52,-.65,-.76);
      }
      reach(arm,blend,atEdge?gripHand:0);
      arm.crossed=0;arm.freePalm=grip===0;arm.frontRest=false;arm.restPalm=0;
      if(arm.palmBasis){
        relaxedFingers(arm);
        fingerDirection.lerp(goal.set(s*.10,-.04,1),grip).normalize();
        pole.lerp(current.set(-s,.06,0),grip).normalize();
        palm(arm,fingerDirection,pole,blend,0,0,0);
      }
      if(atEdge && arm.thumbGrip){
        rotation.copy(identity).slerp(arm.thumbGrip,.30*grip);
        arm.thumb.quaternion.slerp(rotation,blend);
      }
      for(const {node,curl} of arm.digits){
        const angle=-s*curl*((.44-.22*rise)*(1-grip)+(atEdge?.35*grip:0));
        node.rotation.z+=(angle-node.rotation.z)*blend;
      }
    }
  }
  return {pose,contact,keyboardContact,ledgeContact,resetLedge,jump,pointerPlay,waveGoodbye,recline};
}
