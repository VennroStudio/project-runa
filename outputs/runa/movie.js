'use strict';

function createMovieScene(T,vrm,bones,height,measurements={}) {
  const avatar=vrm.scene;
  const vec=(x=0,y=0,z=0)=>new T.Vector3(x,y,z);
  const local=(bone,p)=>avatar.worldToLocal(bone.getWorldPosition(p));
  const smooth=x=>{x=Math.max(0,Math.min(1,x));return x*x*(3-2*x);};
  const ramp=(t,a,b)=>smooth((t-a)/(b-a));
  const leftHip=local(bones.leftUpperLeg,vec()),rightHip=local(bones.rightUpperLeg,vec());
  const thigh=leftHip.distanceTo(local(bones.leftLowerLeg,vec()))/height;
  const seatDepth=(measurements.seatDepth??height*thigh*.24)/height;
  const seatWidth=Math.max(.107,leftHip.distanceTo(rightHip)/height*.53+.062);
  const floorY=measurements.floorY??(bones.leftFoot.getWorldPosition(vec()).y-height*.042);
  const root=new T.Group(),chair=new T.Group(),tub=new T.Group(),seat=new T.Group();
  root.name='Movie spectator';chair.name='Cinema chair';tub.name='Popcorn carton';
  root.add(chair,tub);chair.add(seat);
  const geometries=new Set(),materials=new Map();
  function material(color){
    if(!materials.has(color))materials.set(color,new T.MeshStandardMaterial({color,roughness:.83,side:T.DoubleSide}));
    return materials.get(color);
  }
  function mesh(parent,g,color){
    geometries.add(g);
    const m=new T.Mesh(g,material(color));
    parent.add(m);return m;
  }
  // Loft bevelled cushions, bent plywood and rolled paper edges from closed contours.
  function loft(rows,cap=true){
    const points=rows.flat(2),indices=[],n=rows[0].length;
    for(let i=0;i<rows.length-1;i++)for(let j=0;j<n;j++){
      const a=i*n+j,b=i*n+(j+1)%n;
      indices.push(a,b,b+n,a,b+n,a+n);
    }
    if(cap)for(const [row,top] of [[rows[0],false],[rows[rows.length-1],true]]){
      const offset=points.length/3;
      points.push(...row.flat());
      for(let j=1;j<n-1;j++)indices.push(offset,offset+j+(top?0:1),offset+j+(top?1:0));
    }
    const g=new T.BufferGeometry();
    g.setAttribute('position',new T.Float32BufferAttribute(points,3));
    g.setIndex(indices);g.computeVertexNormals();return g;
  }
  function rounded(w,d,r,y){
    const points=[];
    for(let i=0;i<4;i++){
      const sx=i===0||i===3?1:-1,sz=i<2?-1:1;
      for(let j=0;j<=4;j++){
        const a=-(i*Math.PI/2+j*Math.PI/8);
        points.push([sx*(w-r)+r*Math.cos(a),y,sz*(d-r)+r*Math.sin(a)]);
      }
    }
    return points;
  }
  function cushion(parent,w,d,r,thickness,color){
    return mesh(parent,loft([
      rounded(w-.006,d-.006,r-.004,-thickness/2),
      rounded(w,d,r,-thickness/2+.006),
      rounded(w,d,r,thickness/2-.006),
      rounded(w-.006,d-.006,r-.004,thickness/2)
    ]),color);
  }
  function ring(radius,y,n=40){
    return Array.from({length:n},(_,i)=>{
      const a=-2*Math.PI*i/n;return [radius*Math.cos(a),y,radius*Math.sin(a)];
    });
  }
  const mahogany=0x66383a,velvet=0xad5357,brass=0xc99c62;
  const seatFront=thigh*.79,seatBack=-.106,seatCenter=(seatFront+seatBack)/2;
  const deckHalf=(seatFront-seatBack)/2;
  const frame=cushion(seat,seatWidth,deckHalf,.029,.014,mahogany);
  frame.position.set(0,-.026,seatCenter);
  const pad=cushion(seat,seatWidth-.003,deckHalf-.003,.027,.026,velvet);
  pad.position.set(0,-.013,seatCenter);

  // The wraparound back is intentionally low enough for the eating arm to show.
  const back=new T.Group();seat.add(back);back.position.set(0,.128,seatBack+.001);
  back.rotation.x=-.13;
  function backPanel(w,d,t,color,z){
    const rows=[[-t/2,.006],[-t/2+.003,0],[t/2-.003,0],[t/2,.006]].map(([layer,inset])=>
      rounded(w-inset,d-inset,.027-inset,layer).map(([x,offset,y])=>
        [x,y,z+offset]));
    // Reorient from a horizontal cushion into an upright shell.
    rows.reverse();
    return mesh(back,loft(rows),color);
  }
  backPanel(seatWidth,.071,.015,mahogany,0);
  backPanel(seatWidth-.009,.061,.013,0x96474c,-.009);
  backPanel(seatWidth-.006,.064,.022,velvet,.013);
  // A pair of horizontal brass rivets articulate the plywood rear shell.
  const sphere=new T.SphereGeometry(1,10,7);
  for(const s of [-1,1]){
    for(const dy of [-.035,.035]){
      const rivet=mesh(back,sphere,brass);rivet.scale.set(.0037,.0037,.0025);
      rivet.position.set(s*seatWidth*.69,dy,-.015);
    }
  }
  const legShape=loft([ring(.0065,0,10),ring(.0093,1,10)]);
  const legAxis=vec(0,1,0),legDir=vec();
  const legs=[];
  for(const s of [-1,1])for(const rear of [false,true]){
    const x=s*seatWidth*(rear?.77:.79),z=rear?seatBack+.018:seatFront-.026;
    const leg=mesh(chair,legShape,mahogany);
    legs.push({leg,x,z,rear,s});
    if(rear){
      const upright=mesh(seat,legShape,mahogany);
      upright.position.set(x,-.027,z);
      legDir.set(x*.02,.187,-.014);
      upright.scale.y=legDir.length();upright.quaternion.setFromUnitVectors(legAxis,legDir.normalize());
    }
  }

  for(const s of [-1,1]){
    const x=s*(seatWidth+.007),armZ=seatBack+.095;
    const support=cushion(seat,.009,.056,.008,.075,mahogany);
    support.position.set(x,.036,armZ);
    const armrest=cushion(seat,.018,.088,.015,.022,velvet);
    armrest.position.set(x,.080,armZ);
  }

  const radius=.058,tubHeight=.093;
  const cream=0xffedc4,red=0xc54c44;
  mesh(tub,loft([ring(.043,0),ring(radius,tubHeight)]),cream);
  // The sides of the tapered carton are printed with ten broad vertical stripes.
  const stripePoints=[];
  const top=ring(radius-.00024,tubHeight-.003),base=ring(.04382,.003);
  for(let i=0;i<40;i++)if(i%4<2){
    const j=(i+1)%40;
    stripePoints.push(...base[i],...base[j],...top[j],...base[i],...top[j],...top[i]);
  }
  const stripes=new T.BufferGeometry();
  stripes.setAttribute('position',new T.Float32BufferAttribute(stripePoints,3));
  stripes.computeVertexNormals();mesh(tub,stripes,red);
  mesh(tub,loft([ring(.057,tubHeight-.003),ring(.060,tubHeight-.001),ring(.060,tubHeight+.0015),ring(.056,tubHeight+.003)],false),cream);
  mesh(tub,loft([ring(.042,0),ring(.044,.002),ring(.044,.005)],false),cream);

  // Merge the irregular lobes into one mound, keeping draw calls independent of kernel count.
  const kernelPalette=[0xffe6a3,0xffefb5,0xf6ce7c,0xffe6ae];
  const lobeShape=new T.SphereGeometry(1,7,5).toNonIndexed();
  function kernels(parent,arr){
    const positions=[],normals=[],colors=[];
    const pos=lobeShape.attributes.position,norm=lobeShape.attributes.normal;
    for(const [x,y,z,size,angle] of arr){
      for(let l=0;l<3;l++){
        const a=angle+l*2.0944,ox=.40*size*Math.cos(a),oz=.40*size*Math.sin(a);
        const color=material(kernelPalette[(Math.floor(angle*5)+l)%4]).color;
        for(let i=0;i<pos.count;i++){
          positions.push(x+ox+size*.74*pos.getX(i),y+size*(.15*Math.sin(a)+.72*pos.getY(i)),z+oz+size*.74*pos.getZ(i));
          normals.push(norm.getX(i),norm.getY(i),norm.getZ(i));colors.push(color.r,color.g,color.b);
        }
      }
    }
    const g=new T.BufferGeometry();
    for(const [name,data] of [['position',positions],['normal',normals],['color',colors]])g.setAttribute(name,new T.Float32BufferAttribute(data,3));
    const m=new T.MeshStandardMaterial({vertexColors:true,roughness:.96});
    materials.set(m,m);geometries.add(g);const result=new T.Mesh(g,m);parent.add(result);return result;
  }
  const mound=[];
  for(let i=0;i<27;i++){
    const r=.048*Math.sqrt((i+.25)/27),a=i*2.39996;
    mound.push([Math.cos(a)*r,tubHeight+.015*(1-(r/.054)**2),Math.sin(a)*r,.0083+.002*(.5+.5*Math.sin(i*17)),a]);
  }
  kernels(tub,mound);
  const snack=kernels(root,[[0,0,0,.0063,1.3]]);
  snack.name='Handful of popcorn';lobeShape.dispose();

  const lip=vec(0,.008,.055).multiplyScalar(height);
  // Use the front surface moved by the model's mouth-opening expression to find the lips.
  const lipSamples=[],p=vec();
  for(const bind of vrm.expressionManager?.getExpression('aa')?.binds||[]){
    for(const m of bind.primitives||[]){
      const g=m.geometry,delta=g.morphAttributes.position?.[bind.index];
      if(!delta || !g.morphTargetsRelative)continue;
      const used=g.index?new Set(g.index.array):Array.from({length:delta.count},(_,i)=>i);
      for(const i of used){
        if(p.fromBufferAttribute(delta,i).lengthSq()<1e-8*height*height)continue;
        bones.head.worldToLocal(m.localToWorld(m.getVertexPosition(i,p)));
        if(Math.abs(p.x)<.016*height && p.y>-.025*height && p.y<.08*height)lipSamples.push(p.clone());
      }
    }
  }
  if(lipSamples.length){
    const front=lipSamples.reduce((best,p)=>Math.max(best,p.z),-Infinity);
    const visible=lipSamples.filter(p=>p.z>=front-height*.006);
    lip.set(0,0,0);
    for(const v of visible)lip.add(v);
    lip.divideScalar(visible.length);
  }

  const shoulder=vec(),joint=vec(),wrist=vec(),elbow=vec(),line=vec(),pole=vec(),goal=vec();
  const q=new T.Quaternion(),inv=new T.Quaternion(),palmQ=new T.Quaternion();
  const basis=avatar.matrix.clone(),across=vec(),normal=vec(),direction=vec(),thumb=vec(),fingerTip=vec();
  const arms=['left','right'].map(name=>{
    const sign=name==='left'?1:-1,upper=bones[name+'UpperArm'],lower=bones[name+'LowerArm'],hand=bones[name+'Hand'];
    const index=bones[name+'IndexProximal'],middle=bones[name+'MiddleProximal'],little=bones[name+'LittleProximal'];
    const distal=bones[name+'IndexDistal'],thumbTip=bones[name+'ThumbDistal'];
    let palmBasis=null;
    if(index && middle && little){
      direction.copy(middle.position).normalize();across.subVectors(index.position,little.position);
      across.addScaledVector(direction,-across.dot(direction)).normalize();
      palmBasis=new T.Quaternion().setFromRotationMatrix(basis.makeBasis(direction,across,normal.crossVectors(direction,across))).invert();
    }
    const digits=[];
    for(const [i,f] of ['Index','Middle','Ring','Little'].entries()){
      for(const part of ['Proximal','Intermediate','Distal']){
        const node=bones[name+f+part];if(node)digits.push({node,i});
      }
    }
    return {sign,upper,lower,hand,distal,thumbTip,thumbBase:bones[name+'ThumbMetacarpal'],palmBasis,digits,
      upperAxis:lower.position.clone().normalize(),lowerAxis:hand.position.clone().normalize(),
      a:local(upper,vec()).distanceTo(local(lower,vec())),b:local(lower,vec()).distanceTo(local(hand,vec()))};
  });
  const aim=(bone,rest,start,end,weight)=>{
    goal.subVectors(end,start).normalize().applyQuaternion(avatar.quaternion);
    goal.applyQuaternion(bone.parent.getWorldQuaternion(inv).invert());
    bone.quaternion.slerp(q.setFromUnitVectors(rest,goal),weight);
  };
  function fingerPad(node,arm,out){
    return node.localToWorld(out.set(arm.sign*height*.005,0,0));
  }
  function gripPoint(arm,out){
    fingerPad(arm.distal,arm,out);
    if(arm.sign<0 && arm.thumbTip)out.lerp(fingerPad(arm.thumbTip,arm,joint),.5);
    return out;
  }
  function poseHand(arm,target,forward,towardsThumb,weight,bite){
    const {upper,lower,hand,sign}=arm;
    for(const {node,i} of arm.digits){
      const curl=sign>0?.36+.065*i:.54+.10*i+.10*bite;
      node.rotation.z+=(-sign*curl-node.rotation.z)*weight;
    }
    if(sign<0 && arm.thumbBase && arm.thumbTip && arm.distal){
      const base=arm.thumbBase;
      base.worldToLocal(fingerPad(arm.thumbTip,arm,joint)).normalize();
      base.worldToLocal(fingerPad(arm.distal,arm,goal)).normalize();
      q.setFromUnitVectors(joint,goal).premultiply(base.quaternion);
      base.quaternion.slerp(q,weight);
    }
    const usePalm=arm.palmBasis!==null;
    if(usePalm){
      forward.normalize();across.copy(towardsThumb).addScaledVector(forward,-towardsThumb.dot(forward)).normalize();
      palmQ.setFromRotationMatrix(basis.makeBasis(forward,across,normal.crossVectors(forward,across))).multiply(arm.palmBasis);
    }
    if(arm.distal && usePalm){
      hand.worldToLocal(gripPoint(arm,fingerTip));
      fingerTip.applyQuaternion(palmQ);wrist.subVectors(target,fingerTip);
    }else{
      wrist.copy(target).addScaledVector(forward,-height*.046);
    }
    local(upper,shoulder);line.subVectors(wrist,shoulder);
    const d=Math.min(arm.a+arm.b-height*.0001,Math.max(Math.abs(arm.a-arm.b)+height*.0001,line.length()));
    line.normalize();
    const along=(arm.a*arm.a-arm.b*arm.b+d*d)/(2*d);
    pole.set(sign*.76,-.60,-.46).addScaledVector(line,-pole.dot(line)).normalize();
    elbow.copy(shoulder).addScaledVector(line,along).addScaledVector(pole,Math.sqrt(Math.max(0,arm.a*arm.a-along*along)));
    aim(upper,arm.upperAxis,shoulder,elbow,weight);
    local(lower,joint);aim(lower,arm.lowerAxis,joint,wrist,weight);
    if(usePalm){
      q.copy(palmQ).premultiply(avatar.quaternion).premultiply(hand.parent.getWorldQuaternion(inv).invert());
      hand.quaternion.slerp(q,weight);
    }
  }

  const hip=vec(),knee=vec(),seatPoint=vec(),target=vec(),mouth=vec(),cupBase=vec();
  function update(weight,age,side){
    if(!(weight>.001)){root.removeFromParent();return;}
    if(!root.parent)avatar.add(root);
    local(bones.hips,hip);
    const floor=avatar.worldToLocal(p.set(0,floorY,0)).y;
    const seatY=hip.y-seatDepth*height;
    // Lay out the legs between the measured support plane and the underside of the cushion.
    chair.position.set(hip.x,floor,hip.z);
    const reveal=ramp(weight,0,.75),rise=(seatY-floor)/height;
    chair.scale.setScalar(height*reveal);
    seat.position.y=rise;
    for(const {leg,x,z,rear,s} of legs){
      leg.position.set(x+s*.014,0,z+(rear?-.014:.012));
      legDir.set(x-leg.position.x,Math.max(.001,rise-.025),z-leg.position.z);
      leg.scale.y=legDir.length();leg.quaternion.setFromUnitVectors(legAxis,legDir.normalize());
    }
    const t=Math.max(0,age)%8.6;
    const dip=ramp(t,2.1,2.61)*(1-ramp(t,2.68,3.01));
    const bite=ramp(t,2.73,3.55)*(1-ramp(t,3.90,4.76));
    const lift=ramp(t,1.96,2.58)*(1-ramp(t,2.90,3.46));
    local(bones.rightLowerLeg,knee);local(bones.leftLowerLeg,seatPoint);
    // The supporting hand lifts the carton for the pick, then lowers it onto the near thigh.
    const tubY=hip.y+height*(.036+.013*lift)+Math.max(0,Math.max(knee.y,seatPoint.y)-hip.y)*.55;
    cupBase.set(hip.x-side*height*.074,tubY,hip.z+Math.max(height*.145,(knee.z+seatPoint.z-2*hip.z)*.40));
    tub.position.copy(cupBase);tub.scale.setScalar(height*ramp(weight,.15,.90));
    tub.rotation.z=.070*lift;
    const arch=Math.sin(Math.PI*bite);
    target.set(.044,.034,.005).applyQuaternion(tub.quaternion).multiplyScalar(height).add(cupBase);
    direction.set(-.42,.09,.9);thumb.set(-.45,.88,-.08);
    poseHand(arms[0],target,direction,thumb,weight,0);
    target.set(-.027,.102-.011*dip,-.002).applyQuaternion(tub.quaternion).multiplyScalar(height).add(cupBase);
    mouth.copy(lip);mouth.z+=.003*height;avatar.worldToLocal(bones.head.localToWorld(mouth));
    target.lerp(mouth,bite);target.x-=.034*height*arch;target.z+=.026*height*arch;
    direction.set(.45+.12*bite,-.59+1.12*bite,.67-1.42*bite);
    thumb.set(.40,.85-.78*bite,.28+.61*bite);
    poseHand(arms[1],target,direction,thumb,weight,bite);
    const face=vrm.expressionManager;
    if(face?.getExpression('aa')){
      const open=ramp(t,3.20,3.55)*(1-ramp(t,3.64,3.93));
      const chew=ramp(t,3.92,4.10)*(1-ramp(t,4.76,5.25))*(.5+.5*Math.cos(t*14));
      face.setValue('aa',Math.max(face.getValue('aa')||0,weight*(.20*open+.065*chew)));
    }
    snack.visible=t>2.65 && t<3.80;
    if(snack.visible){
      const arm=arms[1];
      if(arm.distal && arm.thumbTip){
        avatar.worldToLocal(gripPoint(arm,snack.position));
      }else snack.position.copy(target);
      snack.scale.setScalar(height*weight*ramp(t,2.65,2.75)*(1-ramp(t,3.60,3.80)));
    }
  }
  function dispose(){
    root.removeFromParent();
    for(const g of geometries)g.dispose();
    for(const m of materials.values())m.dispose();
  }
  return {update,dispose,chair,tub};
}
