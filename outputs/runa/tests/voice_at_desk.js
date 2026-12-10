// gjs outputs/runa/tests/voice_at_desk.js from project root.
// Run the actual stage clock and desk together with synthetic levels (no audio).
const read=path=>new TextDecoder().decode(imports.gi.GLib.file_get_contents(path)[1]);
const T=Function(read('outputs/runa/vendor/vrm.min.js')+';return Runa3D')();
const createProps=Function(read('outputs/runa/work-props.js')+';return createWorkProps')();
const applyFace=Function(read('outputs/runa/avatar3d.js')+';return applyModelFace')();
function check(v,name){if(!v)throw Error(name);}
async function checkDesk(seated,side){
  const scene=new T.Scene(),bones={};
  for(const [name,y] of Object.entries({chest:1,head:1.35,leftLowerLeg:seated?.84:.43,rightLowerLeg:.45})){
    const joint=new T.Scene();
    joint.position.y=y;scene.add(joint);bones[name]=joint;
  }
  const props=createProps(T,{scene},bones,1.6,null,{screenActivities:false});
  let now=0,next,frame,state,error;
  const avatar={
    work(...args){props.set(...args);},
    update(dt,s){
      state=s;
      frame=props.update(dt,true,null,seated,null,s.thoughtOverlay,false,s.taskMotion,false,s.attention);
      s.terminal=frame?.terminal;
    }
  };
  const window={webkit:{messageHandlers:{runa:{postMessage(m){
    const msg=JSON.parse(m);
    if(msg.kind==='error')error=msg.data;
  }}}}};
  const doc={getElementById:()=>({style:{}}),querySelector:()=>({})};
  const setup=Function('window','document','loadAvatar3D','createWorkCardImages','addEventListener','requestAnimationFrame','performance',
      read('outputs/runa/stage.js').replace('init().catch','return init().catch'));
  await setup(window,doc,async()=>avatar,()=>({}),()=>{},f=>{next=f;},{now:()=>now});
  check(!error,error);
  const api=window.runa;
  const step=(level=0,u=false)=>{now+=40;api.audio(level,u);next(now);};
  api.work('code','room',side);
  for(let i=0;i<80;i++)step();
  const desk=frame.terminal,board=frame.keyboard;
  check(desk.visible && board.visible && state.attention===0,'no phantom voice');
  const taps=()=>Math.max(frame.left.tap,frame.right.tap);
  let beats=0,raised=false;
  for(let i=0;i<210;i++){
    if(i===60)api.expression('surprised');
    if(i===125)api.expression('amused');
    step(i%36<10?0:.42);
    check(frame.terminal===desk && frame.keyboard===board && board.visible && desk.visible,'same visible props');
    if(i>27)check(state.attention>.99 && taps()<.01,'sustained eye contact and typing pause across words');
    if(i===84)check(state.expressionWeight>.95 && state.mouth>0,'speech and surprise overlap');
    if(state.chuckle>.4 && !raised)beats++;
    raised=state.chuckle>.4;
    if(i===148)check(!state.chuckle && !state.laugh && state.smile>.22,'only the smile lingers');
  }
  check(beats===2 && !state.smile,'two brief shoulder beats then neutral');
  for(let i=0;i<14;i++)step();
  check(state.attention>.99 && !state.mouth,'hold the gaze with mouth closed');
  let resumed=false;
  for(let i=0;i<70;i++){step();resumed ||= taps()>.85;}
  check(resumed && state.attention<.001,'resume typing');
  for(const [label,kind] of [['Finding files','scan'],['Reading file','read'],['Running tests','run']]){
    api.workCaption(label,'room');
    for(let i=0;i<22;i++)step();
    check(state.taskMotion.kind===kind && taps()<.02 && frame.typingGlance>.8,'observing '+kind);
    if(kind==='scan')check(Math.abs(frame.scanX)>.005,'scan across results');
  }
  api.expression('ou');
  for(let i=0;i<27;i++){
    step(.45);
    if(i>=1 && i<19)check(state.expressionWeight===1 && state.gesture==='ou','sustained U');
  }
  check(!state.expressionWeight && state.mouth>0,'U returns to normal speech');
  const values={},face={getExpression:()=>true,setValue:(k,v)=>values[k]=v};
  api.expression('ou',.4);
  for(let i=0;i<10;i++)step(.5);
  applyFace(face,state);
  check(values.ou===1 && !values.aa,'hold the opening vowel');
  api.expression('oops');
  for(let i=1;i<=15;i++){
    step(.5);
    applyFace(face,state,1);
    check(!values.neutral && !values.happy && Math.abs(state.carryU+values.sad-1)<.001,'no third face between U and Sad');
    if(i===1)check(values.ou>0 && values.aa>.15,'the first voiced frame starts releasing U');
    if(i===3)check(!values.ou && values.aa>.85 && values.sad<.25,'first word moves lips before Sad settles');
  }
  check(!values.ou && values.sad===1 && values.aa>.8,'regular speech resumes after the blend');
  // Repeat while the previous Sad gesture is still on screen.
  api.expression('ou',.4);
  for(let i=0;i<10;i++)step(.5);
  applyFace(face,state);
  check(values.ou===1 && !values.aa && !values.sad && !state.carryU,'second U starts cleanly');
  api.expression('oops');
  for(let i=0;i<15;i++)step(.5);
  applyFace(face,state);
  check(!values.ou && values.sad===1 && values.aa>.8,'second admission resumes lips');
  // Acoustic fallback is independent of gesture commands and never resets Sad.
  for(let n=0;n<2;n++){
    for(let i=0;i<5;i++)step(.4,true);
    applyFace(face,state);
    check(values.sad===1 && values.ou>.99 && values.aa<.01,'audio rounds lips over Sad');
    for(let i=0;i<3;i++)step(.4);
    applyFace(face,state);
    check(values.aa>.9 && values.ou<.02,'next syllable is free');
  }
  api.expression('ou',1.05);
  for(let i=0;i<6;i++)step(.44);
  for(let i=0;i<4;i++)step(0);
  step(.16);
  applyFace(face,state);
  check(!values.ou && values.aa>.6 && state.gesture==='ou','a short break frees the lips even before a delayed cue');
  api.expression('oops');
  step(.16);
  applyFace(face,state);
  check(!values.ou && values.aa>.6,'a late hand gesture cannot pull the lips back into U');
  api.expression('ou',1.05);
  for(let i=0;i<43;i++)step(0);
  check(!state.expressionWeight && !state.carryU,'no stuck lips when the second beat is cancelled');
  for(let n=0;n<2;n++){
    for(let i=0;i<6;i++)step(.3,true);
    applyFace(face,state);
    check(values.ou>.99 && values.aa<.01 && !state.expressionWeight,'no cue needed');
    for(let i=0;i<14;i++){now+=40;next(now);}
    applyFace(face,state);
    check(!values.ou && !values.aa,'a lost audio stream releases the mouth');
  }
  api.expression('oh');
  for(let i=0;i<9;i++)step(.4,true);
  applyFace(face,state);
  check(values.oh===1 && !values.ou && !values.aa,'directed O takes priority over rounding');
  for(let i=0;i<22;i++)step(.4,true);
  applyFace(face,state);
  check(!values.oh && values.ou>.99 && values.aa<.01,'expired O cannot reopen AA over rounded speech');
  for(const [faceName,preset] of [['sad','sad'],['smile','relaxed'],['neutral','neutral'],['pleased','happy'],['annoyed','angry'],['surprised','surprised']]){
    api.replyFace(faceName);
    for(let i=0;i<440;i++){
      if(i===210)api.workResult('success');
      step(i<100 || (i>=250 && i<310)?0:.35, i===180);
      applyFace(face,state,1,1,1);
      check(values[preset]===1 && !values.ou && !values.oh,'stable face '+faceName);
      if(i===218 || i===437)check(values.aa>.4,'speech remains visible');
      if(i===295)check(!values.aa,'quiet pause retains face but closes mouth');
    }
    api.replyFace(null);
    step(.2);
    applyFace(face,state,1);
    check(values.neutral===1,'neutral speech after release');
  }
  api.replyFace('sad');
  api.chatGestures(false);
  for(let i=0;i<6;i++)step(.4,true);
  applyFace(face,state);
  check(!values.ou && values.aa>.9,'disabled reactions retain original speech');
  for(let i=0;i<12;i++)step();
  for(let i=0;i<5;i++)step(.055/1.55);
  check(state.mouth>.32 && state.mouth<.5,'quiet speech visibly opens lips');
  for(let i=0;i<5;i++)step(.18/1.55);
  check(state.mouth>.76 && state.mouth<.95,'loud vowel retains headroom');
  step(0);
  check(state.mouth>.2 && state.mouth<.5,'brief release between syllables');
  for(let i=0;i<12;i++)step(0);
  check(!state.speaking && !state.mouth && !state.articulation,'silence releases all mouth controls');
  for(let i=0;i<30;i++)step(.40);
  check(state.mouth>0 && state.attention<.01,'muted gestures retain lip sync');
}
const loop=new imports.gi.GLib.MainLoop(null,false);
let failure;
(async()=>{for(const seated of [0,1])for(const side of [-1,1])await checkDesk(seated,side);})()
  .catch(e=>{failure=e;}).finally(()=>loop.quit());
loop.run();
if(failure)throw failure;
print('Voice, gaze, gestures, key release and resumption passed in four desk poses.');
