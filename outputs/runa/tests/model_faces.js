// Exercise the same preset selection as the live renderer, including its first frame.
const read=path=>new TextDecoder().decode(imports.gi.GLib.file_get_contents(path)[1]);
const applyFace=Function(read('outputs/runa/avatar3d.js')+';return applyModelFace;')();
const values={};
const face={
  getExpression:()=>true,
  setValue(k,v){if(!Number.isFinite(v)||v<0||v>1)throw Error(k+' invalid');values[k]=v;}
};
function check(test,label){if(!test)throw Error(label);}
applyFace(face,{});
check(values.neutral===1,'initial pose');
for(const [gesture,name] of Object.entries({smile:'relaxed',pleased:'happy',oops:'sad',annoyed:'angry',surprised:'surprised',oh:'oh',neutral:'neutral'})){
  applyFace(face,{gesture,expressionWeight:1},.6,.3,1);
  check(values[name]===1 && Object.values(values).filter(v=>v>0).length===1,'isolated preset '+name);
}
applyFace(face,{gesture:'oh',expressionWeight:1,blink:1,mouth:.88},1);
check(values.oh===1 && !values.aa && !values.surprised && !values.blink && !values.happy,'O stays intact during speech');
applyFace(face,{gesture:'oh',expressionWeight:0,mouth:.52});
check(!values.oh && values.aa===.52,'live speech resumes');
for(const side of ['left','right']){
  applyFace(face,{gesture:'wink_'+side,expressionWeight:1,wink:1,blink:1});
  check(!values.blink && values.blinkLeft===Number(side==='left') && values.blinkRight===Number(side==='right'),'isolated wink');
}
print('Native expressions, O during voice and independent winks passed.');
