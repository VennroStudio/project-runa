// Run with gjs from the project root. Exercise the shipped prop rig on both
// sides of a ledge, including skin-independent page orientation and gestures.
const read=path=>new TextDecoder().decode(imports.gi.GLib.file_get_contents(path)[1]);
const T=Function(read('outputs/runa/vendor/vrm.min.js')+';return Runa3D')();
const createProps=Function(read('outputs/runa/work-props.js')+';return createWorkProps')();
function check(condition,label){if(!condition)throw Error(label);}
for(const seated of [0,1])for(const side of [-1,1]){
  const scene=new T.Scene(),bones={};
  for(const [name,y] of Object.entries({chest:1,head:1.35,leftLowerLeg:seated?.84:.43,rightLowerLeg:.45})){
    const joint=new T.Scene();
    joint.position.y=y;scene.add(joint);bones[name]=joint;
  }
  const props=createProps(T,{scene},bones,1.6,null,{screenActivities:false});
  const frame=(value,age)=>props.update(.05,true,null,seated,value?{value,age}:null);
  const advance=()=>{for(let i=0;i<64;i++)frame();};
  const hand=side>0?'left':'right';
  props.set('research','test',side);
  advance();
  const book=scene.getObjectByName('Field journal'),lens=scene.getObjectByName('Pocket magnifier');
  const before=lens.position.y;
  check(frame('empty',.9)[hand].point===0 && lens.visible && lens.position.y<before-.07,'empty lowers lens');
  const found=frame('found',.95);
  check(found[hand].point>.98 && found[hand].indexPad>.98 && !lens.visible,'free index points at page');
  check(new T.Vector3(0,0,1).applyQuaternion(book.quaternion).z>.95,'open page faces viewer');
  props.set(null);
  const retreat=frame()[hand].point;
  check(retreat>.5 && retreat<1,'an interrupted hand eases out of pointing');
  advance();
  check(!scene.getObjectByName('Runa work props'),'interrupted book put away');
  props.set('code','test',side);
  advance();
  const typing=frame()[hand].wrist.y;
  for(const quiet of ['failure','cancelled','unknown','empty']){
    check(frame(quiet,.8)[hand].fist===0,'no raised fist for '+quiet);
  }
  const success=frame('success',.78);
  check(success[hand].fist>.98 && success[hand].curl>1 && success[hand].wrist.y>typing+.065,'one hand makes a fist');
  check(success[side>0?'right':'left'].fist===0 && success.keyboard.visible,'other hand stays at board');
  check(frame('success',1.8)[hand].fist===0,'fist releases');
  let peakLook=-Infinity,pressed=false,released=false;
  for(let i=0;i<200;i++){
    const f=frame();
    if(f.typingGlance>.96){
      const target=f.terminal.localToWorld(new T.Vector3(0,.026,0));
      check(f.look.distanceTo(target)<.023,"reads from the terminal");
      pressed||=f[hand].tap>.85;
      released||=f[hand].tap<.15;
    }
    peakLook=Math.max(peakLook,f.look.y);
  }
  check(pressed && released,'looks up while fingers keep typing');
  check(frame().look.y<peakLook-.14,'returns gaze to keys');
  let tappedAgain=false;
  for(let i=1;i<=50;i++){
    const age=i*.05;
    const f=props.update(.05,true,null,seated,null,age);
    check(f.keyboard.visible && f.terminal.visible,'thinking keeps both typing props');
    if(age>=.70 && age<=.90){
      check(f.marks.slice(0,3).every(v=>v>.99) && !f.marks[3],'three questions during typing');
      check(f.typingGlance>.55 && Math.max(f.left.tap,f.right.tap)<.02,'raises gaze and pauses both hands');
    }
    if(age>1.65 && f.typingGlance<.05 && f[hand].tap>.85)tappedAgain=true;
  }
  check(tappedAgain,'typing resumes during a sustained thought');
  check(frame().marks.every(v=>v===0),'ending thought clears the marks');
  props.set(null);advance();props.set('paint','test',side);
  for(let i=0;i<166;i++)frame();
  const brush=scene.getObjectByName('Paintbrush'),cloth=scene.getObjectByName('Folded wiping cloth');
  const paint=scene.getObjectByName('Floating canvas');
  const strokes=()=>paint.children.filter(o=>o.name==='Wet brush stroke').map(o=>o.geometry.drawRange.count);
  // Hold the canvas at exactly four strokes throughout the twirl.
  const ink=strokes().join(','),orientation=brush.quaternion.clone();
  for(let i=0;i<7;i++)frame();
  check(orientation.angleTo(brush.quaternion)>1,'shaft turns during an assessment pause');
  check(strokes().join(',')===ink,'no added pigment during twirl');
  props.set(null);
  let minX=1,maxX=-1,sparkFrames=0;
  for(let i=0;i<60;i++){
    const f=frame();
    if(!f)break;
    if(brush.visible && cloth.parent.visible){
      const tip=cloth.worldToLocal(brush.localToWorld(new T.Vector3(-.028,.034,.002)));
      if(Math.abs(tip.y)<.015 && Math.abs(tip.z-.005)<.0008){
        minX=Math.min(minX,tip.x);maxX=Math.max(maxX,tip.x);
      }
    }
    const spark=scene.getObjectByName('Departing portal spark');
    if(spark?.visible){
      check(!scene.getObjectByName('Pocket portal').visible,'spark departs the closed portal');
      check(f[hand].weight===0 && f.look.distanceTo(spark.getWorldPosition(new T.Vector3()))<1e-6,'released arm while gaze follows the spark');
      sparkFrames++;
    }
  }
  check(maxX-minX>.023 && sparkFrames>6,'bristles traverse the wiping cloth, then a separate spark flies');
  props.set('research','test',side);advance();
  const ribbon=scene.getObjectByName('Bookmark');
  props.set(null);
  let touched=0,placed=false;
  for(let i=0;i<55;i++){
    const f=frame();
    if(!f)break;
    if(f[hand].indexPad>.98){
      const ribbonTip=ribbon.localToWorld(new T.Vector3(0,-.053,.019));
      check(f[hand].wrist.distanceTo(ribbonTip)<.009,'hand follows the moving bookmark');
      touched++;
    }
    if(f.followingSpark){
      props.set('research','test',side);
      const next=frame();
      placed=true;check(!next.followingSpark && !next.operating,'next request immediately replaces the spark');
      break;
    }
  }
  check(touched>=3 && placed,'bookmark laid between the leaves before the next task');
  props.dispose();
  const workstation=createProps(T,{scene},bones,1.6);
  for(const kind of ['research','paint','inspect_image']){
    workstation.set(kind,'test',side);
    let operating=false;
    for(let i=0;i<50;i++){
      if(i===40)workstation.set(null);
      const f=workstation.update(.05,true,null,seated);
      if(!f)continue;
      operating ||= f.operating;
      check(f.workstation && !f.keyboard && !f.terminal,'card has a projection surface');
      check(f.left.weight===0 && f.right.weight===0,'card leaves both arms free');
      for(const name of ['Field journal','Pocket magnifier','Floating canvas','Paintbrush','Instant photograph','Pocket portal','Snap sparkle','Departing portal spark']){
        check(!scene.getObjectByName(name)?.visible,'unexpected image prop: '+name);
      }
    }
    check(operating && !scene.getObjectByName('Runa work props'),'card opens and closes');
  }
  workstation.dispose();
}
print('Verified seated and standing work finishes with either portal orientation.');

{
  const scene=new T.Scene(),bones={};
  for(const [name,y] of Object.entries({chest:1,head:1.35,leftLowerLeg:.43,rightLowerLeg:.43})){
    const joint=new T.Scene();
    joint.position.y=y;scene.add(joint);bones[name]=joint;
  }
  const conductor=createProps(T,{scene},bones,1.6,null,{screenActivities:true});
  conductor.set('computer','conductor',1);
  const states=[];
  const held={left:0,right:0},longest={left:0,right:0};
  for(let i=0;i<510;i++){
    const frame=conductor.update(.05,true,{x:.9,y:.2},0,null);
    if(!frame?.operating)continue;
    const {left,right,look}=frame;
    for(const [name,hand] of Object.entries({left,right})){
      held[name]=hand.weight>.99?held[name]+.05:0;
      longest[name]=Math.max(longest[name],held[name]);
    }
    check(left.point===1 && right.point===1,'both index fingers stay extended');
    const leftOut=left.weight>.01, rightOut=right.weight>.01;
    check(!(leftOut && rightOut),'one hand returns before the other points');
    const state=leftOut?'left':rightOut?'right':'center';
    if(states.at(-1)!==state)states.push(state);
    if(leftOut)check(look.x>0 && left.facing.y>.98 && right.weight===0,'left index up, right arm at rest');
    if(rightOut)check(look.x<0 && right.facing.y>.98 && left.weight===0,'right index up, left arm at rest');
    if(Math.abs(look.x)<1e-6)check(left.weight<1e-4 && right.weight<1e-4,'both arms return to their standing pose');
  }
  check(Math.min(longest.left,longest.right)>=2,'each hand holds the upward point for two seconds');
  check(states.slice(0,9).join(',')==='center,left,center,right,center,left,center,right,center','left-first sequence repeats smoothly');
  let raised=false;
  for(let i=0;i<240 && !raised;i++)raised=conductor.update(.05,true,null,0,null).right.weight>.99;
  check(raised,'right index reaches its high pose before stopping');
  conductor.set(null);
  let previous=1;
  for(let i=0;i<24;i++){
    const frame=conductor.update(.05,true,null,0,null);
    const weight=frame?frame.right.weight*frame.weight:0;
    check(weight<=previous+.001 && previous-weight<.12,'raised hand eases down when the scene ends');
    previous=weight;
  }
  check(previous===0,'right hand returns fully to rest');
  conductor.dispose();
}
