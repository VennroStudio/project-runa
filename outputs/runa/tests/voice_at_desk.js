// gjs outputs/runa/tests/voice_at_desk.js from project root.
// Run the actual stage clock and desk together with synthetic levels (no audio).
const read=path=>new TextDecoder().decode(imports.gi.GLib.file_get_contents(path)[1]);
const T=Function(read('outputs/runa/vendor/vrm.min.js')+';return Runa3D')();
const createProps=Function(read('outputs/runa/work-props.js')+';return createWorkProps')();
const applyFace=Function(read('outputs/runa/avatar3d.js')+';return applySpeechFace')();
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
      frame=props.update(dt,true,null,seated,s.workFinish,s.thoughtOverlay,false,s.taskMotion,false,s.attention);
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
  for(let i=0;i<210;i++){
    step(i%36<10?0:.42);
    check(frame.terminal===desk && frame.keyboard===board && board.visible && desk.visible,'same visible props');
    if(i>27)check(state.attention>.99 && taps()<.01,'sustained eye contact and typing pause across words');
  }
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
  const values={},face={getExpression:()=>true,setValue:(k,v)=>values[k]=v};
  for(let n=0;n<2;n++){
    for(let i=0;i<6;i++)step(.3,true);
    applyFace(face,state,0,0);
    check(values.ou>.99 && values.aa<.01,'audio rounds lips');
    for(let i=0;i<5;i++)step(.3);
    applyFace(face,state,0,0);
    check(values.ou<.01 && values.aa>.9,'regular vowel after rounding');
    for(let i=0;i<14;i++){now+=40;next(now);}
    applyFace(face,state,0,0);
    check(!values.ou && !values.aa,'a lost audio stream releases the mouth');
  }
  check(!api.expression && !api.replyFace && !api.previewFace,'reply emotion commands are absent');
  api.workResult('success');
  for(let i=0;i<24;i++)step(.4);
  applyFace(face,state,0,0);
  check(values.aa>.9 && !values.happy && !values.surprised,'work result preserves ordinary speech');
  for(let i=0;i<12;i++)step();
  for(let i=0;i<5;i++)step(.055/1.55);
  check(state.mouth>.32 && state.mouth<.5,'quiet speech visibly opens lips');
  for(let i=0;i<5;i++)step(.18/1.55);
  check(state.mouth>.76 && state.mouth<.95,'loud vowel retains headroom');
  step(0);
  check(state.mouth>.2 && state.mouth<.5,'brief release between syllables');
  for(let i=0;i<12;i++)step(0);
  check(!state.speaking && !state.mouth,'silence releases all mouth controls');
  for(let i=0;i<30;i++)step(.40);
  check(state.mouth>0 && state.attention>.99,'speech restores lip sync and eye contact');
}
const loop=new imports.gi.GLib.MainLoop(null,false);
let failure;
(async()=>{for(const seated of [0,1])for(const side of [-1,1])await checkDesk(seated,side);})()
  .catch(e=>{failure=e;}).finally(()=>loop.quit());
loop.run();
if(failure)throw failure;
print('Voice, gaze, key release and resumption passed in four desk poses.');
