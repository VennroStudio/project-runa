'use strict';

// Decode GTK's two PNG faces on content changes. A delayed image must never
// remount a card after the activity ends or overwrite a newer search result.
function createWorkCardImages(display){
  const slots=new Map();
  function load(url,previous){
    if(previous?.url===url)return previous;
    const image=new Image();
    const ready=new Promise((resolve,reject)=>{
      image.onload=()=>resolve(image);
      image.onerror=()=>reject(Error('Invalid work card image'));
    });
    image.src=url;
    return {url,ready};
  }
  return {
    set(key,bay,frontURL,backURL){
      const old=slots.get(key);
      if(!bay){
        slots.delete(key);
        display(key,null);
        return;
      }
      if(old?.bay===bay && old.front.url===frontURL && old.back.url===backURL)return;
      const front=load(frontURL,old?.front);
      const next={bay,front,back:backURL===frontURL?front:load(backURL,old?.back),
        shown:old?.bay===bay?old.shown:null};
      slots.set(key,next);
      if(!next.shown)display(key,null);
      Promise.all([next.front.ready,next.back.ready]).then(([front,back])=>{
        if(slots.get(key)!==next)return;
        next.shown={bay,front,back};
        display(key,next.shown);
      }).catch(()=>{
        if(slots.get(key)===next){slots.delete(key);display(key,null);}
      });
    },
    visibleBays(){
      return [...slots.values()].filter(slot=>slot.shown).map(slot=>slot.shown.bay);
    },
    sync(avatar){
      for(const key of ['search','image'])avatar.workCard(key,slots.get(key)?.shown||null);
    }
  };
}

function createWorkCardMeshes(T,scene,corners){
  const root=new T.Group();
  root.name='Work display faces';
  root.matrixAutoUpdate=false;
  root.visible=false;
  scene.add(root);
  const geometries={};
  for(const [bay,points] of Object.entries(corners)){
    const geometry=new T.BufferGeometry().setFromPoints(points);
    geometry.setAttribute('uv',new T.Float32BufferAttribute([0,1,1,1,1,0,0,0],2));
    geometry.setIndex([0,2,1,0,3,2]);
    const reverse=geometry.clone();
    reverse.setIndex([0,1,2,0,2,3]);
    geometries[bay]=[geometry,reverse];
  }
  const slots=new Map();
  function remove(key){
    const pair=slots.get(key);
    if(!pair)return;
    for(const face of pair){
      face.removeFromParent();
      face.material.map.dispose();
      face.material.dispose();
    }
    slots.delete(key);
  }
  return {
    set(key,card){
      if(!card){remove(key);return;}
      let pair=slots.get(key);
      if(!pair){
        pair=[card.front,card.back].map((image,i)=>{
          const map=new T.CanvasTexture(image);
          map.colorSpace=T.SRGBColorSpace;
          const material=new T.MeshBasicMaterial({map,transparent:true,depthWrite:false,alphaTest:.01,toneMapped:false});
          const face=new T.Mesh(geometries[card.bay][i],material);
          root.add(face);
          return face;
        });
        slots.set(key,pair);
      }
      for(let i=0;i<2;i++){
        const face=pair[i],map=face.material.map,image=i?card.back:card.front;
        face.geometry=geometries[card.bay][i];
        if(map.image!==image){map.image=image;map.needsUpdate=true;}
      }
    },
    follow(surface){
      root.visible=!!surface && slots.size>0;
      if(root.visible){
        surface.updateWorldMatrix(true,false);
        root.matrix.copy(surface.matrixWorld);
        root.matrixWorldNeedsUpdate=true;
      }
    },
    dispose(){
      for(const key of slots.keys())remove(key);
      for(const pair of Object.values(geometries))for(const geometry of pair)geometry.dispose();
      root.removeFromParent();
    }
  };
}
