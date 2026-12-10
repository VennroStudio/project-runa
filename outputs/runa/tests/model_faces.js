const read=path=>new TextDecoder().decode(imports.gi.GLib.file_get_contents(path)[1]);
const applyFace=Function(read('outputs/runa/avatar3d.js')+';return applySpeechFace;')();

function check(condition,label){
  if(!condition)throw Error(label);
}

const values={};
const face={
  getExpression:name=>['aa','ou','blink'].includes(name),
  setValue:(name,value)=>values[name]=value,
};
applyFace(face,{mouth:.8,blink:.2},0,0);
check(values.aa===.8 && values.ou===0 && values.blink===.2,'regular speech and blink');
applyFace(face,{mouth:.8,ouWeight:1},0,0);
check(values.aa===0 && values.ou===1,'rounded speech');
applyFace(face,{},0,0);
check(values.aa===0 && values.ou===0,'silence releases the mouth');
check(!('happy' in values) && !('surprised' in values),'only mouth and eyelids are driven');
face.getExpression=name=>name==='aa';
applyFace(face,{mouth:.6,ouWeight:1,blink:.3},0,0);
check(values.aa===.6 && values.blinkLeft===.3 && values.blinkRight===.3,'alternate VRM eyelids and no rounded shape');
print('Neutral speech facial controls passed.');
