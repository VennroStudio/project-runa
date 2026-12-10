// Run with gjs from the workspace root.
const read=path=>new TextDecoder().decode(imports.gi.GLib.file_get_contents(path)[1]);
const T=Function(read('outputs/runa/vendor/vrm.min.js')+';return Runa3D')();
const corners=Function(read('outputs/runa/work-props.js')+';return workstationCorners')()(T);
const make=Function(read('outputs/runa/work-card-meshes.js')+';return createWorkCardMeshes')();
const scene=new T.Scene(),cards=make(T,scene,corners);
const surface=new T.Group();
scene.add(surface);
surface.position.set(.13,.25,.06);
surface.rotation.set(-.31,.86,.04);
const front={},back={};
cards.set('search',{bay:'research',front,back});
cards.follow(surface);
scene.updateMatrixWorld(true);
function check(value,message){if(!value)throw Error(message);}
const group=scene.getObjectByName('Work display faces');
const [a,b]=group.children;
check(group.visible && a.matrixWorld.equals(surface.matrixWorld),'projection and depth geometry use the same transform');
check([a,b].every(face=>face.material.depthTest && !face.material.depthWrite && face.material.transparent && face.material.alphaTest<.1),'glass uses blending and avatar depth on both faces');
check(a.material.map.image===front && b.material.map.image===back,'separate front and rear artwork');
check(a.geometry.index.getX(1)===b.geometry.index.getX(2) &&
      a.geometry.index.getX(2)===b.geometry.index.getX(1),'opposite winding on the reverse');
cards.set('search',{bay:'center',front:{},back});
check(group.children[0]===a && a.geometry.attributes.position.getX(0)===Math.fround(corners.center[0].x),
      'reuse both meshes when moving a card to the central bay');
const frontTexture=a.material.map,rearTexture=b.material.map,shared={};
let frontDisposed=0,rearDisposed=0;
frontTexture.addEventListener('dispose',()=>frontDisposed++);
rearTexture.addEventListener('dispose',()=>rearDisposed++);
cards.set('search',{bay:'center',front:shared,back:shared});
check(a.material.map===frontTexture && b.material.map===frontTexture && rearDisposed===1,
      'identical artwork needs one texture and releases the discarded map');
const refreshed={};
cards.set('search',{bay:'center',front:refreshed,back:refreshed});
check(a.material.map===frontTexture && b.material.map.image===refreshed,
      'updating both sides uploads through a single existing texture');
const resized={width:320,height:180};
cards.set('search',{bay:'research',front:resized,back:resized});
const resizedTexture=a.material.map;
let resizedDisposed=0;
resizedTexture.addEventListener('dispose',()=>resizedDisposed++);
check(resizedTexture!==frontTexture && b.material.map===resizedTexture && frontDisposed===1,
      'dimension changes replace rather than mutate the GPU texture');
cards.set('search',null);
cards.follow(surface);
check(!group.visible && group.children.length===0 && resizedDisposed===1,
      'clearing an activity releases both faces and the shared texture exactly once');
cards.dispose();
check(!group.parent,'model disposal removes all work card geometry');
print('Verified depth-tested front/rear geometry, bay changes and disposal.');
