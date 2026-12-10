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
cards.set('search',null);
cards.follow(surface);
check(!group.visible && group.children.length===0,'clearing an activity releases its faces');
cards.dispose();
check(!group.parent,'model disposal removes all work card geometry');
print('Verified depth-tested front/rear geometry, bay changes and disposal.');
