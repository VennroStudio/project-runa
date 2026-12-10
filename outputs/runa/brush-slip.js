'use strict';

// The sill lives in desktop pixels. Keep the resting grip relative to its owner
// and reconstruct its world position through the current camera on every frame.
function createBrushSlip(T,root,brush,bones,height,camera){
  const vec=()=>new T.Vector3(),quat=()=>new T.Quaternion();
  const start=vec(),savedHand=vec(),landing=vec(),point=vec(),axis=vec(),local=vec();
  const normPos=vec(),grip=vec(),last=vec(),shoulder=vec(),aim=vec(),pos=vec();
  const upright=quat(),flat=quat(),normal=quat(),abortRotation=quat();
  const handle=vec().set(.097,-.112,0).normalize();
  const vertices=brush.children[0].geometry.attributes.position;
  const reachBySide={};
  for(const [side,name] of [[1,'left'],[-1,'right']]){
    const chain=['UpperArm','LowerArm','Hand','MiddleProximal'].map(part=>bones[name+part]).filter(Boolean);
    let length=0;
    for(let i=1;i<chain.length;i++){
      chain[i-1].getWorldPosition(point);chain[i].getWorldPosition(aim);
      length+=point.distanceTo(aim)*(i===3?.8:1);
    }
    reachBySide[side]=length+height*.008;
  }
  const smooth=t=>{t=Math.max(0,Math.min(1,t));return t*t*(3-2*t);};
  let shelf=null,state='',id=null,offset=0,age=0,abortAge=0,attempted=false,opportunities=0;
  let startScale=1,abortScale=1,startRow=0,caught=false;
  function projection(){
    camera.updateMatrixWorld();
    return (camera.right-camera.left)/innerWidth;
  }
  function allowed(x,margin,from){
    return shelf.spans.some(([a,b])=>x-margin>=a && x+margin<=b && from>=a && from<=b);
  }
  function reset(){
    state='';age=0;attempted=false;caught=false;
  }
  function choose(side,unit){
    const arm=side>0?'left':'right';
    bones[arm+'UpperArm'].getWorldPosition(shoulder);
    point.copy(shoulder).project(camera);
    const sx=(1+point.x)*innerWidth/2;
    const preferred=sx+side*.043*height/unit;
    const margin=.083*height/unit;
    let choice=null;
    for(const [a,b] of shelf.spans){
      if(a+margin>b-margin)continue;
      const x=Math.max(a+margin,Math.min(b-margin,preferred));
      if(Math.abs(x-sx)>.12*height/unit)continue;
      landing.set(camera.position.x+camera.left+x*unit,camera.position.y+camera.top-shelf.row*unit,shoulder.z+.024*height);
      if(shoulder.distanceTo(landing)>reachBySide[side])continue;
      // The brush must clear the same opening all the way from the portal.
      brush.getWorldPosition(point).project(camera);
      const portalX=(1+point.x)*innerWidth/2;
      if(portalX<a+margin*.32 || portalX>b-margin*.32)continue;
      if(choice===null || Math.abs(x-preferred)<Math.abs(choice-preferred))choice=x;
    }
    return choice;
  }
  function update(dt,t,side,requested,frame){
    if(!state && (attempted || !requested || !shelf || t<1.53 || t>1.82))return;
    const unit=projection();
    if(!state){
      const x=choose(side,unit);
      if(x===null)return;
      attempted=true;
      if(opportunities++%3!==0)return;
      id=shelf.id;offset=x-shelf.origin;age=0;startRow=shelf.row;caught=false;
      brush.getWorldPosition(start);
      last.copy(start);
      upright.copy(brush.quaternion);startScale=brush.scale.x;
      abortRotation.copy(upright);abortScale=startScale;
      savedHand.copy(frame.left.wrist);
      state='fall';
    }
    age+=dt;
    normPos.copy(brush.position);normal.copy(brush.quaternion);
    const normalScale=brush.scale.x;
    const x=(shelf?.origin||0)+offset;
    const previousX=age<.52 && !caught?(point.copy(last).project(camera).x+1)*innerWidth/2:x;
    const valid=shelf && shelf.id===id && allowed(x,.075*height/unit,previousX);
    const shoulderBone=side>0?bones.leftUpperArm:bones.rightUpperArm;
    shoulderBone.getWorldPosition(shoulder);
    if(valid){
      landing.set(camera.position.x+camera.left+x*unit,
        camera.position.y+camera.top-shelf.row*unit,shoulder.z+.024*height);
    }
    if(state!=='abort' && (!requested || !valid || shoulder.distanceTo(landing)>reachBySide[side])){
      state='abort';abortAge=0;
      start.copy(last);
    }
    brush.visible=true;
    if(state==='abort'){
      abortAge+=dt;
      // Lose the old grip gracefully if the ledge disappears or is covered.
      const close=smooth(abortAge/.20),open=smooth((abortAge-.20)/.20);
      if(close<1){
        brush.position.copy(root.worldToLocal(pos.copy(start)));
        brush.quaternion.copy(abortRotation);brush.scale.setScalar(abortScale*(1-close));
        frame.look.copy(brush.position);
      }else brush.scale.setScalar(normalScale*open);
      if(abortAge>=.40)state='';
      return;
    }
    const fall=Math.min(1,age/.52),roll=smooth((age-.52)/.13);
    const lift=smooth((age-1.42)/.60);
    const handReach=smooth((age-.65)/.64);
    root.worldToLocal(axis.copy(landing).addScaledVector(aim.set(side,0,0),height));
    axis.sub(root.worldToLocal(local.copy(landing))).normalize();
    flat.setFromUnitVectors(handle,axis);
    // Align the lowest actual bristle/handle vertex with the physical frame.
    brush.position.copy(local);brush.quaternion.copy(flat);brush.scale.setScalar(1);
    brush.updateWorldMatrix(true,false);
    const m=brush.matrixWorld.elements;
    let low=Infinity;
    for(let i=0;i<vertices.count;i++)
      low=Math.min(low,m[1]*vertices.getX(i)+m[5]*vertices.getY(i)+m[9]*vertices.getZ(i)+m[13]);
    point.set(.022,-.027,0).applyMatrix4(brush.matrixWorld);
    landing.x-=point.x-landing.x;
    landing.y+=camera.position.y+camera.top-shelf.row*unit-low;
    pos.lerpVectors(start,landing,fall);
    pos.y=start.y+(landing.y-start.y)*fall*fall;
    pos.x-=side*.018*height*fall*(1-roll);
    const canCatch=opportunities%6===4 || startRow-shelf.row>.050*height/unit;
    const intercept=canCatch?smooth((age-.06)/.15)*(1-smooth((age-.44)/.21)):0;
    if(!caught && age>.19 && age<.46 && intercept>.5){
      const arm=side>0?'left':'right';
      bones[arm+'Hand'].getWorldPosition(point);
      if(bones[arm+'MiddleProximal'])point.lerp(bones[arm+'MiddleProximal'].getWorldPosition(aim),.8);
      if(point.distanceTo(pos)<.07*height){
        caught=true;
        start.copy(pos);age=1.42;
      }
    }
    if(caught)pos.copy(start);
    brush.position.copy(root.worldToLocal(pos));
    brush.position.lerp(normPos,lift);
    brush.quaternion.copy(upright).slerp(flat,smooth(fall)).slerp(normal,lift);
    brush.scale.setScalar((startScale+(1-startScale)*smooth(fall))*(1-lift)+normalScale*lift);
    brush.localToWorld(grip.set(.022,-.027,0));root.worldToLocal(grip);
    const reach=caught?1:Math.max(handReach,intercept);
    frame.left.wrist.lerpVectors(savedHand,grip,reach);
    frame.left.weight=1;
    frame.left.pad=1;
    frame.left.curl=.10+.42*(caught?1:smooth((age-1.23)/.17));
    frame.left.facing.lerp(aim.set(.40,-.68,.64).normalize(),reach*(1-lift)).normalize();
    frame.look.copy(grip);
    frame.brushAttention=smooth(age/.30)*(1-lift);
    frame.surprise=Math.sin(Math.PI*Math.min(1,age/.62))*.78;
    brush.getWorldPosition(last);
    abortRotation.copy(brush.quaternion);abortScale=brush.scale.x;
    if(age>=2.02)state='';
  }
  return {update,reset,setShelf(value){shelf=value||null;},get busy(){return !!state;}};
}
