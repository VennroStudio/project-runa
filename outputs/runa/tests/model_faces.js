// Exercise the same preset selection as the live renderer, including its first frame.
const read=path=>new TextDecoder().decode(imports.gi.GLib.file_get_contents(path)[1]);
const [applyFace,createMouth]=Function(read('outputs/runa/avatar3d.js')+';return [applyModelFace,createSpeechMouth];')();
const values={};
const face={
  getExpression:()=>true,
  setValue(k,v){if(!Number.isFinite(v)||v<0||v>1)throw Error(k+' invalid');values[k]=v;}
};
function check(test,label){if(!test)throw Error(label);}
applyFace(face,{});
check(values.neutral===1,'initial pose');
for(const [gesture,name] of Object.entries({smile:'relaxed',pleased:'happy',oops:'sad',annoyed:'angry',surprised:'surprised',oh:'oh',ou:'ou',neutral:'neutral'})){
  applyFace(face,{gesture,expressionWeight:1},.6,.3,1);
  check(values[name]===1 && Object.values(values).filter(v=>v>0).length===1,'isolated preset '+name);
}
applyFace(face,{gesture:'oh',expressionWeight:1,blink:1,mouth:.88},1);
check(values.oh===1 && !values.aa && !values.surprised && !values.blink && !values.happy,'O stays intact during speech');
applyFace(face,{gesture:'oh',expressionWeight:0,mouth:.52});
check(!values.oh && values.aa===.52,'live speech resumes');
for(const age of [.01,.1,.62,.78]){
  const strength=age<.065?.1:1;
  applyFace(face,{gesture:'ou',expressionWeight:strength,gestureAge:age,mouth:1},.85);
  check(values.ou===strength && !values.aa && !values.oh && !values.happy,'U suppresses A even on a loud onset');
}
applyFace(face,{gesture:'oops',expressionWeight:1,mouth:.34});
check(!values.ou && values.sad===1 && values.aa===.34,'the admission returns to normal speech');
for(const side of ['left','right']){
  applyFace(face,{gesture:'wink_'+side,expressionWeight:1,wink:1,blink:1});
  check(!values.blink && values.blinkLeft===Number(side==='left') && values.blinkRight===Number(side==='right'),'isolated wink');
}
for(const [gesture,preset,suffix] of [['pleased','happy','Joy'],['surprised','surprised','Surprised'],['sad','sad','Sorrow']]){
  const weights=[1,0,0];
  const mesh={morphTargetDictionary:{['Fcl_ALL_'+suffix]:0,['Fcl_MTH_'+suffix]:1},morphTargetInfluences:weights};
  const mouth=createMouth({getExpression:key=>[preset,'aa'].includes(key)
    ? {binds:[{index:key==='aa'?2:0,primitives:[mesh]}]}:null});
  let previous=-1;
  for(const level of [0,.1,.45,.85]){
    const state={gesture,expressionWeight:1,mouth:level,articulation:1};
    applyFace(face,state);
    weights[2]=values.aa;
    mouth(state);
    check(values[preset]===1 && state.lipWeight>previous,'syllables retain '+preset);
    check(weights[1]<0 && weights[1]>=-1,'authored mouth is released only during speech');
    previous=state.lipWeight;
  }
  mouth({articulation:0,mouth:0});
  check(weights[1]===0,'restored full expression');
}
for(const shape of ['aa','ih','ou','ee','oh']){
  applyFace(face,{replyFace:shape,blink:1,mouth:.2},1,1,1);
  check(values[shape]===1 && Object.values(values).filter(v=>v>0).length===1,'native face '+shape);
  for(const mouth of [0,.49,.85,0]){
    applyFace(face,{replyFace:shape,replyVoiced:true,mouth,gesture:'surprised',expressionWeight:1},1);
    check(values[shape]===mouth && !values.surprised && !values.happy && (shape==='aa'||!values.aa),'speak with '+shape);
  }
}
for(const [key,eye] of [['closed','blink'],['closed_left','blinkLeft'],['closed_right','blinkRight']]){
  applyFace(face,{replyFace:key,mouth:.6,blink:1},1);
  check(values[eye]===1 && values.blink+values.blinkLeft+values.blinkRight===1 && values.aa===.6,'eyes '+key);
}
createMouth(null)({});
print('Native expressions, O during voice and independent winks passed.');
