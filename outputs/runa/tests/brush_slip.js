// Run with gjs from the repository root.
const read=path=>new TextDecoder().decode(imports.gi.GLib.file_get_contents(path)[1]);
const T=Function(read('outputs/runa/vendor/vrm.min.js')+';return Runa3D')();
const propsFactory=Function('innerWidth',read('outputs/runa/brush-slip.js')+'\n'+read('outputs/runa/work-props.js')+';return createWorkProps')(220);
const check=(condition,label)=>{if(!condition)throw Error(label);};
for(const side of [-1,1]){
  const scene=new T.Scene(),bones={};
  for(const [name,x,y] of [['chest',0,.63],['head',0,.77],['leftUpperArm',.10,.66],['rightUpperArm',-.10,.66],
                           ['leftLowerLeg',.06,.40],['rightLowerLeg',-.06,.40],['leftLowerArm',.36,.63],['rightLowerArm',-.36,.63],
                           ['leftHand',.14,.58],['rightHand',-.14,.58]]){
    bones[name]=new T.Scene();bones[name].position.set(x,y,0);scene.add(bones[name]);
  }
  const camera=new T.OrthographicCamera(-.55,.55,1.3,-.5,.01,12);
  camera.position.z=4;
  const props=propsFactory(T,{scene},bones,1.6,camera,{screenActivities:false});
  const shelf={id:8,origin:-30,row:195,spans:[[0,220]]};
  const paint=()=>{props.set('paint','drawing',side);props.paintShelf(shelf);};
  const frame=()=>props.update(.05,true,{x:0,y:0},1);
  function lowest(brush){
    const p=new T.Vector3(),a=brush.children[0].geometry.attributes.position;
    let low=Infinity;
    for(let i=0;i<a.count;i++)low=Math.min(low,brush.localToWorld(p.fromBufferAttribute(a,i)).y);
    return (camera.top-low)/.005;
  }
  paint();
  let brush,grip;
  for(let i=0;i<58;i++){
    if(i===46){shelf.origin+=7;shelf.row-=3;}
    const f=frame();
    brush=scene.getObjectByName('Paintbrush');
    if(i===45){
      check(Math.abs(lowest(brush)-195)<.05,'bristles rest on the edge');
      grip=brush.getWorldPosition(new T.Vector3());
      check(f.brushAttention>.95 && !f.operating,'gaze and drawing pause at the dropped brush');
    }
    if(i===46){
      const diff=brush.getWorldPosition(new T.Vector3()).sub(grip);
      check(Math.abs(diff.x-.035)<.00001 && Math.abs(diff.y-.015)<.00001,'brush stays on the moved window');
    }
    if(i===56){
      const handle=brush.localToWorld(new T.Vector3(.022,-.027,0));
      check(f[side>0?'left':'right'].wrist.distanceTo(handle)<.001,'pickup uses the actual handle');
    }
  }
  props.paintShelf(null);
  for(let i=0;i<34;i++)frame();
  check(frame().operating,'drawing resumes after a lost support');
  props.set('code','next',side);
  for(let i=0;i<120;i++)frame();
  check(frame().kind==='code' && !brush.visible,'task switch releases brush');
  props.dispose();
}
print('Brush contact, moving support, mirrored pickup and interruption passed');
