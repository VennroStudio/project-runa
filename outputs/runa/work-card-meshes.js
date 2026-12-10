'use strict';

// Decode GTK's PNG artwork on content changes. A delayed image must never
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
    set(key,bay,frontURL,backURL=frontURL){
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
  function updateTexture(image,map){
    if(map?.image===image)return map;
    if(map && map.image.width===image.width && map.image.height===image.height){
      map.image=image;
      map.needsUpdate=true;
      return map;
    }
    map?.dispose();
    map=new T.CanvasTexture(image);
    map.colorSpace=T.SRGBColorSpace;
    return map;
  }
  function remove(key){
    const slot=slots.get(key);
    if(!slot)return;
    for(const face of slot.faces){
      face.removeFromParent();
      face.material.dispose();
    }
    slot.front.dispose();
    slot.back?.dispose();
    slots.delete(key);
  }
  return {
    set(key,card){
      if(!card){remove(key);return;}
      let slot=slots.get(key);
      if(!slot){
        const faces=geometries[card.bay].map(geometry=>{
          const material=new T.MeshBasicMaterial({transparent:true,depthWrite:false,alphaTest:.01,toneMapped:false});
          const face=new T.Mesh(geometry,material);
          root.add(face);
          return face;
        });
        slot={faces,front:null,back:null};
        slots.set(key,slot);
      }
      slot.front=updateTexture(card.front,slot.front);
      if(card.back===card.front){
        // The usual glass card shows the same image on both sides.
        slot.back?.dispose();
        slot.back=null;
      }else{
        slot.back=updateTexture(card.back,slot.back);
      }
      for(let i=0;i<2;i++){
        const face=slot.faces[i];
        face.geometry=geometries[card.bay][i];
        face.material.map=i===1 && slot.back ? slot.back : slot.front;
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
