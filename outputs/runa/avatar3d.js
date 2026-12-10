'use strict';

// A glance starts in the eyes. The head catches up, pauses, then follows
// the eyes back. Shuffle complete sets so long idle sessions vary naturally.
function createIdleMotion(random=Math.random){
  const looks={left:[-.69,.10],right:[.68,.04],up:[-.30,.52],down:[.23,-.52],hair:[0,0]};
  let bag=[],posture='',last='',current='',age=0,hold=0,delay=3;
  const motion={eyesX:0,eyesY:0,headX:0,headY:0,hairTime:-Infinity};
  function envelope(t){
    const smooth=x=>{x=Math.max(0,Math.min(1,x));return x*x*(3-2*x);};
    return smooth(t/.58)*(1-smooth((t-hold)/.85));
  }
  return function update(dt,pose,available){
    if(pose!==posture){
      posture=pose;bag=[];current='';delay=2.5+random()*2;
    }
    if(!available){
      current='';delay=Math.max(delay,2);
    }else if(!current && (delay-=dt)<=0){
      if(!bag.length)bag=Object.keys(looks).filter(name=>name!=='hair'||pose==='still');
      let choices=bag.filter(name=>name!==last);
      if(!choices.length)choices=bag;
      current=choices[Math.floor(random()*choices.length)];
      last=current;bag.splice(bag.indexOf(current),1);
      age=0;hold=1.1+random()*1.25;
    }
    age+=dt;
    const [x,y]=looks[current]||looks.hair;
    const eyeWeight=envelope(age),headWeight=envelope(age-.20);
    const blend=1-Math.exp(-dt*12);
    motion.eyesX+=(x*eyeWeight-motion.eyesX)*blend;
    motion.eyesY+=(y*eyeWeight-motion.eyesY)*blend;
    motion.headX+=(x*headWeight-motion.headX)*blend;
    motion.headY+=(y*headWeight-motion.headY)*blend;
    motion.hairTime=current==='hair'?age-1.36:-Infinity;
    if(current && age>(current==='hair'?3.65:hold+1.10)){
      current='';delay=3.0+random()*4.5;
    }
    return motion;
  };
}

// Choose a single authored expression. Only its intensity changes during
// a cue. Mouth shapes and eyelids are independent controls in the same VRM.
const cueFaces = Object.freeze({
  smile:'relaxed', relaxed:'relaxed', pleased:'happy', amused:'happy',
  sad:'sad', oops:'sad', annoyed:'angry', surprised:'surprised',
  closed:'neutral', closed_left:'neutral', closed_right:'neutral',
  startled:'surprised', neutral:'neutral', wink_left:'neutral', wink_right:'neutral'
});
const modelFaces = ['neutral','relaxed','happy','angry','sad','surprised'];
function applyModelFace(face,state,joy=0,anger=0,idea=0,doze=0,yawn=0) {
  // The selected VRoid face lasts until the message ends. Transient body
  // motion, work results and the speech mouth cannot replace it.
  const held=state.replyFace;
  const cue=held||state.gesture;
  const speechShape=held && ['aa','ih','ou','ee','oh'].includes(held) && face.getExpression(held);
  let name=cueFaces[cue], strength=held?1:(state.expressionWeight||0);
  if(speechShape)name=held;
  // O and U are standalone VRoid vowels. Keep the resting eyes and
  // brows, including when a result smile is active behind the voice cue.
  const vowel=!held && state.expressionWeight>0 && (cue==='oh'||cue==='ou') && face.getExpression(cue)?strength:0;
  const carryU=state.carryU && face.getExpression('ou')?state.carryU:0;
  if(vowel)name=cue;
  if(!held && cue==='amused')strength=Math.max(state.laugh||0,state.smile||0);
  if(!held && state.speaking && !strength && !carryU){
    name='neutral';strength=1;
  }
  if(!name || (!strength && !carryU)){
    strength=Math.max(anger,idea,joy);
    name=!strength?'neutral':strength===anger?'angry':strength===idea?'surprised':'happy';
  }
  if(!face.getExpression(name))name='neutral';
  if(name==='neutral')strength=1;
  const set=(key,value)=>{
    if(face.getExpression(key))face.setValue(key,Number.isFinite(value)?Math.max(0,Math.min(1,value)):0);
  };
  for(const key of modelFaces)set(key,key===name?strength:0);
  const wink=held?Number(held==='closed_left'||held==='closed_right'):state.wink||0;
  const blink=held==='closed'?1:Math.max(state.blink||0,.91*doze,.74*yawn)*(1-wink);
  const paired=face.getExpression('blink')?0:blink;
  const separate=face.getExpression('blinkLeft') && face.getExpression('blinkRight');
  const freeEyes=speechShape||name==='happy'||name==='surprised'||vowel?1-strength:1-carryU;
  set('blink',freeEyes*Math.max(blink,separate?0:wink));
  set('blinkLeft',freeEyes*(paired+(cue==='wink_left'||held==='closed_left'?wink:0)));
  set('blinkRight',freeEyes*(paired+(cue==='wink_right'||held==='closed_right'?wink:0)));
  set('ih',0);
  set('ee',0);
  if(speechShape){
    // Show the original vowel before voice. Once speaking, articulate with
    // that same shape, closing on quiet syllables without blending in AA.
    set('aa',0);set('oh',0);set('ou',0);
    set(held,state.replyVoiced?state.mouth:1);
    return;
  }
  set('oh',cue==='oh'?vowel:0);
  const lipsU=!held && face.getExpression('ou')?(state.ouWeight??(cue==='ou'?vowel:carryU)):0;
  set('ou',lipsU);
  // Keep A out of the vowel attack, then follow the voice independently
  // of the remaining eye/head transition.
  const rounding=!held && cue==='ou' && state.gestureAge<.065 && face.getExpression('ou')?1
    :Math.max(cue==='oh'?vowel:0,lipsU);
  const openFace=name==='surprised'||name==='happy';
  const freeMouth=(openFace?1-.50*strength:1)*(1-rounding);
  set('aa',freeMouth*Math.max(state.mouth||0,.49*yawn));
}

// VRoid supplies the mouth part of each full-face pose separately. During
// speech, release that part only so the eyes and brows never pulse with audio.
function createSpeechMouth(face){
  const parts=[];
  for(const suffix of ['Joy','Surprised','Sorrow']){
    const preset={Joy:'happy',Surprised:'surprised',Sorrow:'sad'}[suffix];
    for(const bind of face?.getExpression(preset)?.binds||[]){
      for(const mesh of bind.primitives||[]){
        const keys=mesh.morphTargetDictionary;
        const mouth=keys?.['Fcl_MTH_'+suffix];
        if(mouth==null || keys['Fcl_ALL_'+suffix]!==bind.index)continue;
        parts.push({values:mesh.morphTargetInfluences,full:bind.index,mouth});
      }
    }
  }
  const aa=face?.getExpression('aa')?.binds?.find(b=>b.primitives?.length);
  return state=>{
    const voice=state.articulation||0;
    const level=state.mouth||0;
    for(const {values,full,mouth} of parts){
      // Preserve the authored curve on vowels and close it on consonants.
      values[mouth]=-values[full]*voice*(.93-.43*level);
    }
    state.lipWeight=aa?.primitives[0].morphTargetInfluences[aa.index]||0;
  };
}

async function loadAvatar3D(modelURL='assets/runa.vrm', canvas=document.getElementById('avatar3d'), send=notify) {
  const T = Runa3D;
  // WebKit supports XMLHttpRequest for local desktop assets.
  function readAsset(path,type) {
    return new Promise((resolve,reject)=>{
      const request=new XMLHttpRequest();
      request.open('GET',path);
      request.responseType=type;
      request.onload=()=>request.response ? resolve(request.response) : reject(Error(path));
      request.onerror=()=>reject(Error(path));
      request.send();
    });
  }
  const [bytes,walkClip,danceTurn,danceSwing] = await Promise.all([
    readAsset(modelURL,'arraybuffer'),readAsset('assets/walk-cycle.json','json'),
    readAsset('assets/dance-turn.json','json'),readAsset('assets/dance-swing.json','json')
  ]);
  const loader = new T.GLTFLoader();
  loader.register(parser => new T.VRMLoaderPlugin(parser));
  const gltf = await loader.parseAsync(bytes, '');
  const vrm = gltf.userData.vrm;
  if(!vrm?.humanoid || vrm.meta.metaVersion!=='1')throw Error('A VRM 1.0 humanoid model is required');
  const applySpeechMouth=createSpeechMouth(vrm.expressionManager);
  let renderer,props,movie,workCards,disposed=false;
  function dispose(){
    if(disposed)return;
    disposed=true;
    props?.dispose?.();
    movie?.dispose();
    workCards?.dispose();
    const geometries=new Set(),materials=new Set(),textures=new Set(),skeletons=new Set();
    vrm.scene.traverse(mesh=>{
      if(mesh.geometry)geometries.add(mesh.geometry);
      if(mesh.skeleton)skeletons.add(mesh.skeleton);
      if(mesh.material)for(const m of [].concat(mesh.material))materials.add(m);
    });
    for(const material of materials){
      for(const value of Object.values(material))if(value?.isTexture)textures.add(value);
      for(const entry of Object.values(material.uniforms||{}))if(entry?.value?.isTexture)textures.add(entry.value);
      material.dispose();
    }
    for(const t of textures){t.dispose();t.source?.data?.close?.();}
    for(const g of geometries)g.dispose();
    for(const sk of skeletons)sk.dispose();
    renderer?.dispose();renderer?.forceContextLoss();
  }
  try{
  renderer = new T.WebGLRenderer({canvas, alpha:true, antialias:true});
  renderer.setClearColor(0, 0);
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const scene = new T.Scene();
  scene.add(vrm.scene, new T.AmbientLight(0xffffff, .52));
  const light = new T.DirectionalLight(0xffffff, 2.63);
  light.position.set(-1.7, 2.7, 2.4);
  scene.add(light);
  const camera = new T.OrthographicCamera(-1, 1, 1, 0, .01, 12);
  camera.position.z = 4;
  const bones = {};
  for (const name of Object.keys(vrm.humanoid.humanBones)) {
    bones[name] = vrm.humanoid.getNormalizedBoneNode(name);
  }
  // Long VRoid locks should settle after a turn or crouch without whipping
  // past the shoulder. Keep the rig's original collisions and gravity.
  const headDescendants=new Set();
  vrm.humanoid.getRawBoneNode('head').traverse(b=>headDescendants.add(b));
  for(const joint of vrm.springBoneManager?.joints || []){
    if(!headDescendants.has(joint.bone) && !/hair/i.test(joint.bone.name))continue;
    joint.settings.dragForce=Math.max(joint.settings.dragForce,.80);
    joint.settings.stiffness=Math.max(joint.settings.stiffness,1.55);
  }
  const position = new T.Vector3();
  const bonePosition = (name) => bones[name].getWorldPosition(position);
  const bounds = new T.Box3().setFromObject(vrm.scene, true);
  const height = bounds.max.y - bounds.min.y;
  if(![...bounds.min.toArray(),...bounds.max.toArray()].every(Number.isFinite) || height<=0)throw Error('Could not measure the model geometry');
  for(const side of ['left','right']){
    for(const [a,b] of [['UpperArm','LowerArm'],['LowerArm','Hand'],['UpperLeg','LowerLeg'],['LowerLeg','Foot']]){
      const first=bones[side+a],second=bones[side+b];
      const length=first && second?first.getWorldPosition(position).distanceTo(second.getWorldPosition(new T.Vector3())):0;
      if(!(length>height*.00001)){
        throw Error('Invalid VRM limb length: '+side+a);
      }
    }
  }
  const viewHeight = height * 1.035;
  const bottom = bounds.min.y - .012 * height;
  const hipRest = bonePosition('hips').y;
  const profile=createRigProfile(T,vrm,bones,bounds);
  const measure=createAvatarBounds(T,profile,bones,camera,canvas,send);
  const drape=createSkirtDrape(T,vrm,bones,height,profile);
  const cloth=createClothContact(T,vrm,bones,height,profile);
  const gait=createGait(vrm,bones,walkClip,bounds);
  const cycleLength=gait.cycleLength;
  const dance=createDance(T,vrm,bones,height,{dance:danceTurn,dance_swing:danceSwing});
  const clearDanceArms=createDanceContact(T,vrm,bones,height);
  const arms=createPosture(T,vrm,bones,height);
  props=createWorkProps(T,vrm,bones,height);
  profile.sweeps=captureWorkSweeps(T,vrm,bones,height,props);
  props.dispose();
  props=createWorkProps(T,vrm,bones,height,camera);
  const aim={x:0,y:0};
  let artPose=null, renderedFace=null;
  const corners=workstationCorners(T);
  const projectWorkstation=createWorkstationProjection(T,camera,corners);
  workCards=createWorkCardMeshes(T,scene,corners);
  const handPoint=new T.Vector3();
  const layerAnchor={x:0,y:0,width:0};
  const screenBox={x:0,y:0,width:0,height:0};
  const keyTarget=new T.Vector3(),lineTarget=new T.Vector3(),viewerTarget=new T.Vector3();
  let typingLean=0, startledPose=0, curiousPose=0, happyPose=0;
  let workReady=false,stowing=false,operating=null,conducting=false;
  let walked=0, walkBlend=0, remaining=Infinity;
  let standingWidth=0;
  let takeoff=0, flight=0, landing=0, edgeRow=.33, edgeColumn=null, apex=.5;
  let mode = 'still', direction = 1, seated = 0, yaw = 0;
  let reclined=0, reclineSide=1, perchRow=1, baseWidth=0;
  let elapsed=0, restWeight=0, movieWeight=0, movieAge=0, movieSide=1;
  let activeClip=null, clipAge=0, clipOffset=0, framingAge=0;
  let movieCameraX=0, movieFacing=1, musicWeight=0;
  const updateIdle=createIdleMotion();
  let requestedWork=null;
  let gestureTime=0, irritation=0, serial=null, quiet=0;
  let goodbyeStarted=-Infinity;
  let pointer={x:0,y:0,strength:0};
  let highFiveAt=-Infinity,clapAt=-Infinity,reconcileAt=-Infinity;
  let previousFold=0,reconcileFold=0;
  let seatSwing=0,seatSwingVelocity=0;
  const ease = (current, target, rate, dt) => current + (target-current) * (1-Math.exp(-rate*dt));
  let spinStart=0, cueSent=false, baseHeight=0, snapToFloor=false;
  const smooth=x=>{x=Math.max(0,Math.min(1,x));return x*x*(3-2*x);};
  const ramp=(t,a,b)=>smooth((t-a)/(b-a));
  function finish(kind){
    if(!cueSent){cueSent=true;send(kind,serial ?? true);}
  }
  function resize() {
    const w=innerWidth, h=innerHeight, figureHeight=baseHeight || h, aspect=w/figureHeight;
    // The reclining canvas grows sideways at the same pixels per world unit.
    const half=Math.max(viewHeight/2,standingWidth*figureHeight/(2*(baseWidth||w)));
    // Keep one logical pixel below the support, independent of pixel ratio,
    // pose, selected size, and the extra canvas below a ledge.
    const cy=bounds.min.y+half-2*half/figureHeight;
    const cx=0;
    camera.left = cx-half*aspect; camera.right = cx+half*aspect;
    camera.top=cy+half; camera.bottom=camera.top-2*half*h/figureHeight;
    camera.updateProjectionMatrix();
    if(canvas.width!==Math.floor(w*renderer.getPixelRatio()) || canvas.height!==Math.floor(h*renderer.getPixelRatio())) renderer.setSize(w,h,false);
  }
  function turn(name,x,y,z,blend) {
    const r = bones[name].rotation;
    r.x += (x-r.x)*blend;
    r.y += (y-r.y)*blend;
    r.z += (z-r.z)*blend;
  }
  function pose(dt, state, snap=false) {
    gestureTime+=dt;
    elapsed+=dt;
    clipAge+=dt;
    framingAge+=dt;
    const seatedDance=activeClip && mode==='sit';
    const overlay=activeClip && mode==='still';
    const danceAge=overlay?clipAge:gestureTime;
    const danceFrame=overlay?dance.sample(activeClip,danceAge):
      mode==='dance' || mode==='dance_swing'?dance.sample(mode,danceAge):null;
    const standingRest=mode==='still' || mode==='annoyed';
    restWeight=snap?Number(standingRest):ease(restWeight,Number(standingRest),5,dt);
    const breath=Math.sin(elapsed*1.45), sway=Math.sin(elapsed*.64);

    const watching=mode==='cinema';
    if(watching){
      movie??=createMovieScene(T,vrm,bones,height,{floorY:bounds.min.y,seatDepth:profile.seatDepth});
      movieAge=gestureTime;
    }
    movieWeight=watching?ramp(gestureTime,0,.8):Math.max(0,movieWeight-dt*3);
    const resting=mode==='still';
    const cursor=state.pointerPlay || pointer;
    const atRest=resting || mode==='sit';
    musicWeight=ease(musicWeight,(state.musicSway || seatedDance) && atRest?(requestedWork?.45:1):0,5,dt);
    const musicRock=musicWeight*Math.sin(elapsed*5.4);
    const musicNod=musicWeight*(.5-.5*Math.cos(elapsed*10.8));
    const conversationalPose=!watching && !danceFrame;
    const expressionWeight=conversationalPose?(state.expressionWeight||0):0;
    startledPose=ease(startledPose,state.gesture==='startled'?expressionWeight:0,9,dt);
    // An interesting discovery draws her closer. The defensive recoil is
    // reserved for an actual fright. Eyes lead the tilt and a small answering nod.
    curiousPose=ease(curiousPose,state.gesture==='surprised'?expressionWeight:0,14,dt);
    const discovery=curiousPose*ramp(state.gestureAge||0,.16,.54);
    const settleNod=discovery*(1-ramp(state.gestureAge||0,.56,.90));
    happyPose=ease(happyPose,state.gesture==='pleased'?expressionWeight:0,8,dt);
    const happyBeat=state.gesture==='pleased'
      ? ramp(state.gestureAge,.57,.97)*(1-ramp(state.gestureAge,1.08,1.65)):0;
    // Sheepish recognition: shoulders draw in, the eyes dart aside and
    // the head follows before she looks back at the person speaking.
    const slip=state.gesture==='oops'?expressionWeight:0;
    const aside=state.gesture==='ou'?.65*expressionWeight*ramp(state.gestureAge||0,.04,.35)
      :.65*(state.carryU||0)+slip*(1-ramp(state.gestureAge||0,1.10,1.78));
    const tuck=slip*ramp(state.gestureAge||0,.06,.37)*(1-ramp(state.gestureAge||0,.61,1.32));
    const contactAge=elapsed-highFiveAt;
    const recoil=atRest?ramp(contactAge,0,.085)*(1-ramp(contactAge,.085,.38)):0;
    const greetingSmile=atRest?ramp(contactAge,0,.16)*(1-ramp(contactAge,.38,.86)):0;
    const reliefAge=elapsed-reconcileAt,clapAge=elapsed-clapAt;
    const free=atRest && !artPose && !operating;
    const relief=free?ramp(reliefAge,0,.24)*(1-ramp(reliefAge,.70,1.10)):0;
    const reliefNod=relief*ramp(reliefAge,.27,.54)*(1-ramp(reliefAge,.54,.88));
    const clap=free?ramp(clapAge,.20,.53)*(1-ramp(clapAge,1.04,1.37)):0;
    const clapClose=ramp(clapAge,.54,.72)*(1-ramp(clapAge,.77,.91));
    const speaking=state.mouth>.025 || state.laugh>.02;
    quiet=atRest && !requestedWork && !stowing && !artPose && !operating && !speaking && !cursor.strength && !(state.gesture && state.gestureAge<2)?quiet+dt:0;
    const sleepy=!activeClip && !state.musicSway && quiet>=55?(quiet-55)%48:-1;
    const yawn=ramp(sleepy,0,1.3)*(1-ramp(sleepy,2,3.8));
    const doze=ramp(sleepy,4,8)*(1-ramp(sleepy,22,25));
    const laugh=(state.laugh || 0)*(1-irritation);
    const chuckle=(state.chuckle || 0)*(1-irritation);
    const laughAtRest=resting || mode==='sit';
    // Behind the terminal a full forward bend hides her eyes. Keep the
    // shoulder beats, but take most of the bow out of a seated laugh.
    const bow=operating==='code' && laughAtRest?.24:1;
    // The feet settle first. The shoulder and head follow the hand a little later.
    const arrivalTime=mode==='arrive'?gestureTime:0;
    const weightShift=ramp(arrivalTime,.35,1.30)*(1-ramp(arrivalTime,2.77,3.98));
    const brushLean=ramp(arrivalTime,1.09,2.20)*(1-ramp(arrivalTime,2.76,3.65));
    for(const [side,sign] of [['left',1],['right',-1]]){
      const clavicle=bones[side+'Shoulder'];
      if(clavicle)clavicle.rotation.z=sign*((laughAtRest?1:.55)*(.055*laugh+.18*chuckle)
        +.16*tuck+.17*startledPose+(sign<0?.12:.04)*happyPose+.12*irritation-.13*relief+.08*clap+(sign>0?.10:-.025)*brushLean)+.035*musicRock;
    }
    const idle=updateIdle(dt,mode,!activeClip && quiet>.5 && !yawn && !doze && !greetingSmile && !clap && !relief);
    const glance=resting && state.gesture==='glance' && state.gestureAge<2.18?ramp(state.gestureAge,0,.62)*(1-ramp(state.gestureAge,1.3,2.18)):0;
    const idleHairTime=resting && state.gesture==='hair' && state.gestureAge<3.6?state.gestureAge-1.36:idle.hairTime;
    const travelAnger=mode==='annoyed' || mode==='sit_annoyed';
    const impatient=travelAnger || (state.gesture==='annoyed' && state.gestureAge<2.75);
    const angerTime=travelAnger?gestureTime:state.gestureAge*1.52/2.75;
    const reclining=mode==='recline';
    const targetRecline=Number(reclining);
    if(reclining)reclineSide=direction;
    if(reclined!==targetRecline){
      reclined=snap?targetRecline:ease(reclined,targetRecline,9,dt);
      if(Math.abs(reclined-targetRecline)<.001)reclined=targetRecline;
    }
    const seatedPose=mode==='sit' || mode==='sit_annoyed' || reclining;
    const peek=mode==='peek', up=mode==='peek_up', down=mode==='peek_down';
    irritation=ease(irritation,Number(impatient),8,dt);
    const shake=impatient?irritation*Math.sin(angerTime*15)*.15*(1-ramp(angerTime,.82,1.12)):0;
    const angryFold=impatient && (travelAnger || resting || seatedPose)?ramp(angerTime,.09,.43)*(1-ramp(angerTime,1.04,1.48)):0;
    const fold=Math.max(angryFold,free?reconcileFold*(1-ramp(reliefAge,0,.48)):0);
    previousFold=fold;
    const lean=peek ? direction*.49*ramp(gestureTime,.16,.53) : 0;
    const walk=mode==='walk';
    const catching=mode==='catch_edge', vault=mode==='vault', holding=mode==='peek_hold';
    const dismount=mode==='dismount';
    const jumping=catching || vault || mode==='jump' || dismount;
    const grip=holding?1:catching?ramp(flight,.60,.96):vault?1-ramp(flight,.09,.32):0;
    const airborne=jumping?Math.sin(Math.PI*flight):0;
    const kneeLoad=jumping?(vault?.25:1)*Math.sin(Math.PI*takeoff*.5)*(1-ramp(flight,0,.14))
      + (catching?0:Math.sin(Math.PI*landing)):0;
    const arrival=mode==='arrive' || mode==='settle', rising=mode==='rise';
    const onLedge=arrival || rising || seatedPose || dismount;
    // Uncross the legs and release the seated camera anchor during push-off.
    const perched=dismount?1-ramp(takeoff+flight*4,0,1.04):Number(seatedPose);
    // The same choreography runs backwards from the seat to the standing edge.
    const action=mode==='settle'?2.50+gestureTime*1.55:arrival?Math.max(0,gestureTime-.55):rising?Math.max(2.42,5.25-gestureTime*1.72):0;
    const crouch=(arrival||rising)?ramp(action,2.52,3.54)*(1-ramp(action,3.64,4.64)):0;
    const settle=watching?ramp(gestureTime,.20,1.35):dismount || seatedPose?perched:ramp(action,3.43,4.71);
    const brace=(arrival||rising)?ramp(action,2.65,3.62)*(1-ramp(action,4.48,5.10)):0;
    const blend = snap ? 1 : 1-Math.exp(-dt*12);
    seated = snap ? Number(onLedge) : ease(seated,settle,10,dt);
    const artWeight=artPose && (resting || seatedPose)?artPose.weight:0;
    const artYaw=.12*artWeight;
    const targetYaw = watching?movieFacing*2.65:danceFrame?0:conducting && (resting || mode==='warp_in') ? Math.PI : artYaw ||
      direction * (walk ? Math.PI/2 : catching || holding ? 1.07 : vault ? 1.07+.31*ramp(flight,.09,.32) : jumping ? 1.38 : peek ? .33 : 0);
    const delta = Math.atan2(Math.sin(targetYaw-yaw),Math.cos(targetYaw-yaw));
    const outgoing=mode==='warp_out', incoming=mode==='warp_in' || mode==='arrive';
    if(outgoing || (incoming && gestureTime<.46)){
      const t=Math.min(1,gestureTime/.42);
      yaw=outgoing?spinStart+Math.PI*t*t:-Math.PI*(1-t)*(1-t);
      if(conducting && mode==='warp_in')yaw+=Math.PI;
      canvas.style.opacity=String(outgoing?1-ramp(t,.40,1):ramp(t,0,.68));
    }else{
      yaw+=delta*blend;
      if(canvas.style.opacity!=='1')canvas.style.opacity='1';
    }
    vrm.scene.rotation.y = yaw;
    const strideScale=profile.kind==='rigid'?.78:1;
    const phase = (walked*(camera.top-camera.bottom)*(baseHeight||innerHeight)/innerHeight/(cycleLength*strideScale))%1;
    const deg = Math.PI/180;
    if(seatSwing || seatSwingVelocity){
      // Exact damped spring step, including the small rebound after the window stops.
      const decay=Math.exp(-6*dt),cos=Math.cos(8*dt),sin=Math.sin(8*dt);
      const amplitude=(seatSwingVelocity+6*seatSwing)/8;
      const next=decay*(seatSwing*cos+amplitude*sin);
      seatSwingVelocity=decay*8*(amplitude*cos-seatSwing*sin)-6*next;
      seatSwing=next;
      if(Math.abs(next)<.0002 && Math.abs(seatSwingVelocity)<.002)seatSwing=seatSwingVelocity=0;
    }
    if(bones.chest)turn('chest',+.052*tuck-.145*startledPose+.085*discovery+.08*happyPose+.055*brushLean+bow*(.10*laugh+.12*chuckle)+(down ? .26 : up ? -.18 : 0)-breath*.025*(restWeight+.55*seated)-.015*restWeight+.095*artWeight+.14*typingLean,.15*brushLean+.045*restWeight+.23*artYaw+.12*idle.headX,+.07*happyPose-.077*brushLean-lean*.43-(.028+.009*sway)*restWeight+.065*artYaw,blend);
    if(walk){
      const strideWeight=Math.min(ramp(walked,0,.11),ramp(remaining,0,.11));
      walkBlend=ease(walkBlend,strideWeight,18,dt);
      gait.apply(phase,walkBlend);
    }else{
      walkBlend=0;
      gait.reset();
      // Shift through the torso so the standing soles stay planted.
      bones.hips.rotation.set(.018*seated+.005*restWeight,(-.13+.012*sway)*restWeight,-.09*restWeight+.055*weightShift);
      for (const [prefix,sign] of [['left',1],['right',-1]]) {
        // Rest on the left leg, with the right knee relaxed and slightly forward.
        const free=prefix==='right';
        const cross=profile.kind==='rigid'?0:ramp(seated,.36,.98);
        turn(prefix+'UpperLeg',-(free?.19:.035)*weightShift-.61*kneeLoad-(free?.82:.48)*airborne-(free?.22:.36)*grip-2.02*crouch*(1-seated)-(profile.kind==='rigid'?1.18:1.50)*seated-(free?0:.35)*cross+(free?-.20:.055)*restWeight,
             (free?-.09*restWeight:0)+(free?-.06:.12)*cross,sign*.038*crouch+(free?.075:-.42)*cross+(free?.177:.062)*restWeight,blend);
        turn(prefix+'LowerLeg',(free?.34:.07)*weightShift+1.22*kneeLoad+(free?1.17:.90)*airborne+.61*grip+.035+(free?.305:.035)*restWeight+2.55*crouch*(1-seated)+((free?1.49:1.75)+.018*Math.sin(elapsed*1.38+sign))*seated,0,seatSwing*(free?.85:1),blend);
        turn(prefix+'Foot',-(free?.17:.038)*weightShift-.57*kneeLoad+.13*airborne-.23*grip-.53*crouch*(1-seated)+(.08+.06*Math.sin(elapsed*1.78+sign-.35))*seated+(free?-.147:-.11)*restWeight,
             sign*.14*restWeight,0,blend);

      }
      turn('spine',.045*weightShift+.26*kneeLoad+.12*airborne+.48*grip+.38*crouch+.58*brace*(1-seated)+.14*seated+(laughAtRest?bow*(.13*laugh+.19*chuckle):0)+.19*irritation+(.015+.010*breath)*restWeight,.065*weightShift+.095*restWeight+direction*.16*irritation,-lean+.26*brace*(1-seated)+(.093-.012*sway)*restWeight+.055*musicRock,blend);
    }
    const reclineBeat=activeClip && mode==='recline'?Math.sin(clipAge*6)*ramp(clipAge,0,.4):0;
    if(reclined){
      // Roll from the hips and extend the legs along the sill. Incline the
      // rib cage back up toward the supporting elbow to keep the face visible.
      turn('hips',.05,0,reclineSide*1.50,reclined);
      turn('spine',.08,0,-reclineSide*.38,reclined);
      if(bones.chest)turn('chest',-.04,0,-reclineSide*.17,reclined);
      for(const [side,sign] of [['left',1],['right',-1]]){
        const upper=sign===reclineSide;
        turn(side+'UpperLeg',upper?-.46:-.12,upper?reclineSide*.58:0,reclineSide*(upper?.035:.08),reclined);
        turn(side+'LowerLeg',upper?.72:.20,0,0,reclined);
        turn(side+'Foot',-.14+.13*reclineBeat*sign,0,0,reclined);
      }
    }
    // Express the supporting plane in character space before the arm IK.
    vrm.scene.position.y=0;
    let planted=walk?gait.walkHeight(phase,walkBlend,ramp(walked,0,.13),strideScale):gait.floorOffset();
    const standingPlane=bounds.min.y-planted;
    const pelvisPlane=bonePosition('hips').y-profile.seatDepth;
    const support=dismount || seatedPose?perched:ramp(action,3.08,4.23);
    const plane=standingPlane+(pelvisPlane-standingPlane)*support;
    // Position, facial expression, desk and hand contacts have independent
    // lifetimes. During a spin the avatar and its displays share canvas opacity.
    const available=workReady && !watching && !danceFrame && (!conducting || resting);
    const movingAnchor=!atRest || (seated>.01 && seated<.99);
    const handsBusy=jumping || holding || peek || up || down || reclining;
    const attention=!conducting && !handsBusy && conversationalPose
      ? (state.attention??expressionWeight):0;
    const workFrame=props.update(dt,available,aim,seated,state.workFinish,state.thoughtOverlay,
      movingAnchor,state.taskMotion,handsBusy,attention);
    if(workFrame && !conducting){
      // Keep the desk alive. Let the supporting hand brace the ledge,
      // and allow both arms to catch the monitor during a crossing.
      workFrame.right.weight*=1-brace;
      if(handsBusy)workFrame.left.weight=workFrame.right.weight=0;
    }
    typingLean=ease(typingLean,workFrame?.kind==='code'?workFrame.weight*(1-.65*workFrame.typingGlance)*(1-attention):0,6,dt);
    artPose=workFrame && !workFrame.followingSpark && workFrame.kind==='think'?workFrame:null;
    if(workFrame?.operating && workFrame.kind!==operating){
      operating=workFrame.kind;
      send('workOperating',operating);
    }
    if(stowing && (!workFrame || workFrame.followingSpark)){
      stowing=false;
      conducting=false;
      send('workStowed',true);
    }
    let gazeX=watching?.12*Math.sin(movieAge*.48):state.x;
    let gazeY=watching?.23+.04*Math.sin(movieAge*.68):state.y;
    if(workFrame?.look && !handsBusy){
      const head=vrm.scene.worldToLocal(bonePosition('head'));
      const to=workFrame.look;
      const weight=workFrame.weight;
      gazeX+=weight*(Math.max(-1,Math.min(1,(to.x-head.x)/(height*.20)))-gazeX);
      gazeY+=weight*(Math.max(-1,Math.min(1,(to.y-head.y)/(height*.28)))-gazeY);
    }
    if(workFrame?.scanX && !handsBusy)gazeX+=workFrame.scanX*5;
    if(workFrame && attention){
      gazeX*=1-attention;
      gazeY*=1-attention;
    }
    const play=atRest && !clap && !relief && workFrame?.kind!=='code' && workFrame?.kind!=='computer'?Math.max(0,Math.min(1,cursor.strength||0)):0;
    gazeX+=(cursor.x-gazeX)*play;
    gazeY+=(cursor.y-gazeY)*play;
    arms.pointerPlay?.(play,cursor.x,cursor.y,cursor.side,recoil);
    const study=artPose?.weight||0;
    const thoughtful=artPose?.kind==='think';
    const watchBrush=workFrame?.brushAttention||0;
    const emotionWeight=state.expressionWeight||0;
    const sadness=state.gesture==='sad'?emotionWeight:0;
    const calm=state.gesture==='relaxed'?emotionWeight:0;
    const thinkingTilt=workFrame && state.thoughtOverlay>0
      ? .048*ramp(state.thoughtOverlay,0,.7)*(.8+.2*Math.cos(state.thoughtOverlay*1.6)) : 0;
    const headEmotion=conversationalPose ? .21*sadness+.18*tuck-.20*startledPose-.16*curiousPose+.115*settleNod-.08*happyPose+.08*calm : 0;
    if(bones.neck)turn('neck',.036*brushLean-.035*seated+study*(thoughtful?-.055:.15)+watchBrush*.30+.14*typingLean,gazeX*watchBrush*.38,0,blend);
    turn('head',.10*brushLean+.075*musicNod+headEmotion-.25*idle.headY+.19*doze-.14*yawn-.21*laugh+.16*chuckle-.085*recoil+.20*reliefNod+.10*irritation-.21*grip+.016*breath*restWeight-.085*seated+.32*typingLean+state.nod-gazeY*7*deg*.65-.10*(workFrame?.typingGlance||0)*(1-attention)+(down ? .35 : up ? -.35 : 0),
         -.32*aside-.14*brushLean+.50*idle.headX+gazeX*(.147+.25*study+(workFrame?.kind==='computer'?.30*workFrame.weight:0))+direction*.10*irritation+shake+(state.resultShake||0)+.25*glance+(peek ? direction*.24*ramp(gestureTime,.16,.53) : 0),thinkingTilt+.16*slip-.215*discovery+.13*happyPose-.04*startledPose-.16*brushLean-.070*musicRock+lean*.35+.038*glance-.115*laugh+study*(thoughtful?.15:.06),blend);
    if(reclined)turn('head',-.11+.055*reclineBeat+state.nod,-reclineSide*.10+gazeX*.10,-reclineSide*.40,reclined);
    props.followHead?.(workFrame);
    const edgeHeight=camera.top-edgeRow*(camera.top-camera.bottom)-planted;
    if(jumping || holding)arms.jump(dt,takeoff,flight,apex,landing,grip,edgeHeight,direction,catching||holding||vault,holding,vault);
    else arms.pose(mode,seated,walkBlend,phase,dt,gestureTime,brace,plane,idleHairTime,elapsed,fold,laughAtRest?laugh:0,workFrame,direction,(camera.right-camera.left)/2,workFrame?0:clap,clapClose,relief,startledPose,happyPose,happyBeat,atRest?curiousPose:0,atRest?slip:0);
    if(reclined)arms.recline(reclineSide,reclined,pelvisPlane);
    if(danceFrame){
      dance.apply(danceFrame);
      clearDanceArms(dt,danceAge);
      planted=gait.floorOffset();
    }
    const face=vrm.expressionManager;
    if(face){
      const joy=Math.max(state.smile||0,state.laugh||0,danceFrame?.weight*.32||0,
        .67*greetingSmile,.73*clap,.36*relief);
      const idea=state.speaking?0:workFrame?.surprise||0;
      applyModelFace(face,state,joy,irritation,idea,doze,yawn);
    }
    if(vrm.lookAt){
      vrm.lookAt.yaw=-14*aside+90*Math.max(-1,Math.min(1,gazeX*.83*(1-Math.abs(idle.eyesX))+.39*idle.eyesX));
      vrm.lookAt.pitch=-90*Math.max(-1,Math.min(1,gazeY*.68*(1-Math.abs(idle.eyesY))+.30*idle.eyesY));
    }
    // Plant the lowest foot on the floor, then anchor the sitting surface at 55% of the desktop window.
    const seat = bottom + viewHeight*.45 + height*.09 - hipRest;
    vrm.scene.position.y=watching?planted:onLedge?0:(1-seated)*planted+seated*seat;
    // Keep the ledge fixed in screen pixels, with all subpixel motion in the
    // same rendered frame as the skeleton. Camera motion adds no spring impulse.
    camera.position.y=onLedge?plane-bounds.min.y:0;
    camera.position.x=watching?ease(camera.position.x,movieCameraX,12,dt):reclineSide*reclined*.10*(camera.right-camera.left);
    if(activeClip && !onLedge)camera.position.x+=clipOffset*(camera.right-camera.left)/innerWidth*(1-ramp(framingAge,0,.7));
    if(reclined && onLedge){
      const elbow=bonePosition(reclineSide>0?'rightLowerArm':'leftLowerArm').y;
      const contactPlane=plane+(elbow-height*.009-plane)*reclined;
      const base=baseHeight||innerHeight;
      const row=reclining?perchRow:dismount?(1-1/base)+(perchRow-1+1/base)*reclined:1-1/base;
      camera.position.y=contactPlane-camera.top+row*base/innerHeight*(camera.top-camera.bottom);
    }
    if(walk)gait.plant();
    movie?.update(movieWeight,movieAge,movieSide);
    vrm.update(dt);
    applySpeechMouth(state);
    drape(seated,dt);
    cloth.update(seated,dt);
    if(!danceFrame && reclined<.01 && movieWeight<.001)arms.contact(cloth,seated,brace,plane,resting);
    if(catching || holding || vault){
      const span=camera.top-camera.bottom;
      const surfaceY=camera.position.y+camera.top-edgeRow*span;
      const seamX=edgeColumn===null?null:camera.position.x+camera.left+edgeColumn*(camera.right-camera.left);
      arms.ledgeContact(surfaceY,span/innerHeight,seamX,mode,flight,direction,grip);
    }
    if(workFrame?.keyboard && !handsBusy)arms.keyboardContact(workFrame.keyboard,brace);
    workCards.follow(workFrame?.workstation);
    state.deskAttention=Boolean(atRest && workFrame?.terminal && attention>.85);
    state.workstation=workFrame?.workstation?projectWorkstation(workFrame.workstation,innerWidth,innerHeight):null;
    state.terminal=null;
    if(workFrame?.terminal){
      const pane=workFrame.terminal;
      if(vrm.lookAt && !handsBusy){
        pane.localToWorld(lineTarget.set(workFrame.scanX||0,.026,0));
        workFrame.keyboard.localToWorld(keyTarget.set(0,0,.0112));
        keyTarget.lerp(lineTarget,workFrame.typingGlance);
        // Look past the glass toward the viewer. Keep the target in world
        // space and blend directions of equal length so the eyes don't snap.
        if(attention && atRest){
          bones.head.getWorldPosition(viewerTarget);
          viewerTarget.z+=viewerTarget.distanceTo(keyTarget);
          viewerTarget.x-=.26*height*aside;
          keyTarget.lerp(viewerTarget,attention);
        }
        vrm.lookAt.lookAt(keyTarget);
        vrm.lookAt.update(dt);
      }
      if(state.workstation){
        const q=state.workstation.center;
        screenBox.quad=q;
        screenBox.x=Math.min(q[0][0],q[1][0],q[2][0],q[3][0]);
        screenBox.y=Math.min(q[0][1],q[1][1],q[2][1],q[3][1]);
        screenBox.width=Math.max(q[0][0],q[1][0],q[2][0],q[3][0])-screenBox.x;
        screenBox.height=Math.max(q[0][1],q[1][1],q[2][1],q[3][1])-screenBox.y;
        screenBox.faceWidth=.258*handPoint.setFromMatrixColumn(pane.matrixWorld,0).length()*innerWidth/(camera.right-camera.left);
        screenBox.faceHeight=.153*handPoint.setFromMatrixColumn(pane.matrixWorld,1).length()*innerHeight/(camera.top-camera.bottom);
        state.terminal=screenBox;
        const [tl,tr,,bl]=q;
        const area=(tr[0]-tl[0])*(bl[1]-tl[1])-(tr[1]-tl[1])*(bl[0]-tl[0]);
        props.terminalText(state.terminalCaption,area/Math.max(.0001,screenBox.faceWidth*screenBox.faceHeight));
      }
    }
    if(holding || peek || up || down){
      const age=(performance.now()-goodbyeStarted)/1000;
      if(age>=0 && age<1.2){
        arms.waveGoodbye(direction,age,(camera.right-camera.left)/2);
        vrm.humanoid.update();
        vrm.scene.updateMatrixWorld(true);
      }
    }
    state.layerAnchor=null;
    if(workFrame && state.searching && !state.speaking && !state.terminal){
      bones.head.getWorldPosition(handPoint);
      handPoint.x+=height*.14;
      camera.updateMatrixWorld();
      handPoint.project(camera);
      layerAnchor.x=(1+handPoint.x)*innerWidth/2;
      layerAnchor.y=(1-handPoint.y)*innerHeight/2;
      state.layerAnchor=layerAnchor;
    }
    const offeredSide=play && !workFrame && !fold && !laugh && !brace?(cursor.side || (cursor.x<0?-1:1)):0;
    if(standingWidth){
      const cinemaBounds=measure(dt,mode,pelvisPlane+vrm.scene.position.y,seated,baseHeight||innerHeight,
        offeredSide,watching && movieWeight>.98?movie:null);
      if(cinemaBounds){
        // Move the visible silhouette to the inner edge of the native window.
        const gap=direction>0?cinemaBounds.left-2:cinemaBounds.right-innerWidth+2;
        if(Math.abs(gap)>1)movieCameraX=camera.position.x+gap*(camera.right-camera.left)/innerWidth;
      }
    }
    if(outgoing && gestureTime>=.42)finish('hidden');
    if(mode==='warp_in' && gestureTime>=.44)finish('visible');
    if(arrival && action>=5.28)finish('seated');
    if(mode==='sit_annoyed' && gestureTime>=1.52)finish('protested');
    if(rising && gestureTime>=1.72)finish('stood');
  }
  pose(0,{x:0,y:0,nod:0,mouth:0,smile:0,blink:0},true);
  const standing=new T.Box3().setFromObject(vrm.scene,true);
  standingWidth=2*Math.max(Math.abs(standing.min.x),Math.abs(standing.max.x))*1.035;
  profile.preferredAspect=Math.max(.74,Math.ceil(100*standingWidth/viewHeight)/100);
  resize();
  send('loadedModel',vrm.meta.name+' '+(vrm.meta.version||''));
  return {
    resize,dispose,
    workCard:workCards.set,
    waveGoodbye(){goodbyeStarted=performance.now();},
    captureMotion(){
      const joints=Object.fromEntries(Object.entries(bones).map(([name,b])=>[name,b.quaternion.toArray()]));
      return {joints,gestureTime,seated,reclined,reclineSide,yaw,walked,walkBlend,remaining,spinStart,cueSent,quiet,restWeight};
    },
    restoreMotion(s){
      ({gestureTime,seated,reclined,reclineSide,yaw,walked,walkBlend,remaining,spinStart,cueSent,quiet,restWeight}=s);
      for(const [name,q] of Object.entries(s.joints||{}))bones[name]?.quaternion.fromArray(q);
      resize();
    },
    cursorPlay(x,y,strength,side){pointer={x,y,strength,side};},
    highFive(clap=false){highFiveAt=elapsed;if(clap)clapAt=elapsed;},
    reconcile(){reconcileAt=elapsed;reconcileFold=previousFold;},
    work(kind,context,side,compact=false){
      requestedWork=kind;
      if(kind)conducting=kind==='computer';
      props.set(kind,context,side,compact);
      operating=null;
      stowing=kind===null;
    },
    workPositioned(ready){workReady=ready;},
    workAim(x,y){aim.x=x;aim.y=y;},
    danceClip(clip,offset){
      if(activeClip===clip)return;
      if(activeClip && mode==='still')dance.reset();
      activeClip=clip;clipAge=0;clipOffset=offset;framingAge=0;
    },
    danceFraming(offset){clipOffset=offset;framingAge=0;},
    cinemaFacing(side){movieFacing=side<0?-1:1;},
    viewport(height,width=0){baseHeight=height;baseWidth=width;resize();},
    perchRow(row){perchRow=row;},
    paintShelf(value){props.paintShelf(value);},
    seatShift(distance){
      if(mode==='sit')seatSwing=Math.max(-.35,Math.min(.35,seatSwing-distance*2.7));
    },
    set(next,d,grounded=false,sequence=null) {
      serial=sequence;
      if(next!=='sit')seatSwing=seatSwingVelocity=0;
      if(grounded)snapToFloor=true;
      if(next!==mode || d!==direction){
        if(!['peek_hold','vault'].includes(next) || d!==direction)arms.resetLedge();
        if(mode==='dance' || mode==='dance_swing')dance.reset();
        if(next==='walk')gait.begin();
        // A hover can shorten an arrival already in progress. Preserve its seated depth.
        const elapsed=next==='settle' && mode==='arrive'?Math.max(0,(gestureTime-.55-2.50)/1.55):0;
        walked=0;remaining=Infinity;gestureTime=elapsed;spinStart=yaw;cueSent=false;
      }
      if(next==='cinema' && (mode!==next || direction!==d))movieSide=movieFacing=d;
      if(mode!==next || d!==direction)movieCameraX=0;
      if(mode!==next)quiet=0;
      mode=next;direction=d;resize();
    },
    jumpFrame(prepare,t,impact,row=.33,peak=.5,column=null){takeoff=prepare;flight=t;landing=impact;edgeRow=row;apex=peak;edgeColumn=Number.isFinite(column)?column:null;},
    advance(distance,left=Infinity) { walked+=distance;remaining=left; },
    update(dt,state) {
      pose(snapToFloor?0:dt,state,snapToFloor);
      snapToFloor=false;
      renderer.render(scene,camera);
      // Report only after a frame with the selected expression has been drawn.
      const face=vrm.expressionManager;
      const current=face && (state.replyFace || state.expressionWeight>.01 || state.ouWeight>.9)
        ? ['oh','ou','ih','ee','happy','angry','sad','surprised','relaxed','blinkLeft','blinkRight','blink','neutral','aa'].find(k=>face.getExpression(k) && face.getValue(k)>.9) || null
        : null;
      if(current!==renderedFace){
        renderedFace=current;
        send('renderedFace',current);
      }
    }
  };
  }catch(error){dispose();throw error;}
}
