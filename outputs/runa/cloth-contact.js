'use strict';

// Pose the dress in character coordinates, where the knees, fingers and
// garment can be compared even as the desktop window and model turn.
function createClothContact(T, vrm, bones, height, profile) {
  const vec=()=>new T.Vector3(), matrix=()=>vrm.scene.matrix.clone();
  const worldInverse=matrix(), corrected=vec(), resting=vec();
  const hips=vec(), hipsRest=bones.hips.getWorldPosition(vec()), knee=vec(), from=vec(), to=vec();
  const smooth=x=>{x=Math.max(0,Math.min(1,x));return x*x*(3-2*x);};
  const panels=[], triangles=[], spheres=[], edges=[];
  const surfaceNodes=new Map(), seenEdges=new Set(), span=vec();

  const skinMatrices=new Map(), blends=[];
  vrm.scene.traverse(mesh=>{
    if(!profile.garmentMeshes.has(mesh))return;
    const g=mesh.geometry,ids=g.index?.array || Array.from({length:g.attributes.position.count},(_,i)=>i);
    const attrs=g.attributes, indices=attrs.skinIndex, weights=attrs.skinWeight;
    const vertices=new Map(), byIndex=[], palette=new Map();
    const layer=/CLOTH_02/.test(mesh.material.name)?0:height*.003;
    for(const id of new Set(ids)){
      const bind=vec().fromBufferAttribute(attrs.position,id);
      const rest=mesh.localToWorld(bind.clone()).sub(hipsRest);
      if(rest.y>height*.078)continue;
      const influences=[], blendKey=[];
      let skirtWeight=0;
      for(let j=0;j<4;j++){
        const w=weights.getComponent(id,j);
        if(!w)continue;
        const idx=indices.getComponent(id,j),bone=mesh.skeleton.bones[idx];
        if(profile.panelBones.has(bone))skirtWeight+=w;
        const inverse=mesh.skeleton.boneInverses[idx];
        let m=skinMatrices.get(inverse);
        if(!m){
          m={bone,inverse,value:matrix()};
          skinMatrices.set(inverse,m);
        }
        influences.push([m.value,w]);blendKey.push(idx,w);
      }
      if(skirtWeight<.001)continue;
      // A shared node at UV/material seams keeps both sides sewn together.
      const key=[rest.x,rest.y,rest.z].map(n=>Math.round(n*100000)).join(',');
      let node=surfaceNodes.get(key);
      if(!node){
        node={n:surfaceNodes.size,p:vec(),mobility:smooth((height*.065-rest.y)/(height*.095)),layer:0};
        surfaceNodes.set(key,node);
      }
      node.layer=Math.max(node.layer,layer);
      const u=Math.max(0,Math.min(1,(height*.064-rest.y)/(height*.237)));
      const cos=Math.cos(Math.atan2(rest.x/.94,rest.z));
      const cut={frontal:smooth((cos+.35)/1.12),back:smooth((-cos-.05)/.90),
        advance:smooth(u/.84),fold:smooth((u-.61)/.39),lapWeight:smooth(u/.50),waistWeight:smooth(u/.28)};
      const keyBlend=blendKey.join(',');
      let blend=palette.get(keyBlend);
      if(!blend){
        blend={influences,skin:matrix(),unskin:matrix()};
        palette.set(keyBlend,blend);blends.push(blend);
      }
      const v={id,cut,bind:bind.applyMatrix4(mesh.bindMatrix),rest,p:node.p,node,blend};
      vertices.set(id,v);byIndex[id]=v;
    }
    if(!vertices.size)return;
    // The positions in the GLB are shared with other materials of the body.
    mesh.geometry=g.clone();
    panels.push({vertices,mesh,layer,bindInverse:mesh.bindMatrix.clone().invert()});
    for(let i=0;i<ids.length;i+=3){
      const a=byIndex[ids[i]],b=byIndex[ids[i+1]],c=byIndex[ids[i+2]];
      if(!a || !b || !c)continue;
      triangles.push([a.p,b.p,c.p]);
      for(const [u,v] of [[a,b],[b,c],[c,a]]){
        const key=Math.min(u.node.n,v.node.n)+':'+Math.max(u.node.n,v.node.n);
        if(u.node===v.node || seenEdges.has(key))continue;
        seenEdges.add(key);
        edges.push({a:u.node,b:v.node,length:u.rest.distanceTo(v.rest)});
      }
    }
  });

  // The split overskirt and lace leave gaps when bent over a knee. A dark
  // slip hangs inside the hem, stretching over both thighs during the fold.
  let lining=null;
  const rings=4, columns=48;
  if(panels.length && profile.lining){
    const geometry=new T.BufferGeometry(),indices=[];
    geometry.setAttribute('position',new T.Float32BufferAttribute(new Float32Array(rings*columns*3),3));
    for(let row=1;row<rings;row++){
      for(let i=0;i<columns;i++){
        const a=(row-1)*columns+i,b=(row-1)*columns+(i+1)%columns;
        indices.push(a,b,a+columns,b,b+columns,a+columns);
      }
    }
    geometry.setIndex(indices);
    const material=new T.MeshBasicMaterial({color:0x29233f,side:T.DoubleSide,transparent:true});
    lining=new T.Mesh(geometry,material);
    lining.name='Подкладка юбки';
    lining.frustumCulled=false;
    vrm.scene.add(lining);
  }
  const widths=[.063,.078,.084,.085],levels=[.035,.018,-.015,-.062];
  function drapeLining(seated,kneeFront,kneeX){
    if(!lining)return;
    lining.visible=seated>.32;
    if(!lining.visible)return;
    lining.material.opacity=smooth((seated-.32)/.5);
    const pos=lining.geometry.attributes.position;
    for(let row=0;row<rings;row++){
      for(let i=0;i<columns;i++){
        const a=i/columns*Math.PI*2,f=Math.cos(a),side=Math.sin(a);
        const lap=(1+f)*.5;
        const radius=widths[row]*height;
        const depth=row<2?(row===0?.052:.085)*height:kneeFront*(row===2?.64:.70);
        const front=smooth(Math.max(0,f)/.90);
        const x=hips.x+side*radius+kneeX*front*row/3;
        const z=hips.z+Math.min(0,f)*height*.055+front*depth;
        const y=hips.y+height*(levels[row]-.02*(1-lap));
        pos.setXYZ(row*columns+i,x,y,z);
      }
    }
    pos.needsUpdate=true;
  }

  // Tapered thigh, knee and calf volumes follow the actual limb positions.
  for(const side of ['left','right']){
    for(const [a,b,r0,r1,count] of [['UpperLeg','LowerLeg',.051,.036,10],['LowerLeg','Foot',.034,.019,7]]){
      for(let i=0;i<=count;i++){
        const t=i/count;
        spheres.push({a:bones[side+a],b:bones[side+b],t,r:height*(r0+(r1-r0)*t),p:vec()});
      }
    }
  }
  // Grid indices use offsets from the garment, so the grids move with the hips.
  const bins={x:new Map(),y:new Map(),z:new Map()}, pool=[];
  const cell=v=>Math.floor(v/(height*.024));
  function indexTriangle(tri,axis,h,v){
    const grid=bins[axis], [a,b,c]=tri;
    const u0=cell(Math.min(a[h],b[h],c[h])),u1=cell(Math.max(a[h],b[h],c[h]));
    const v0=cell(Math.min(a[v],b[v],c[v])),v1=cell(Math.max(a[v],b[v],c[v]));
    for(let i=u0;i<=u1;i++)for(let j=v0;j<=v1;j++){
      const key=i*8192+j;
      let list=grid.get(key);
      if(!list){list=pool.pop()||[];grid.set(key,list);}
      list.push(tri);
    }
  }
  const supports=[bones.hips,bones.leftLowerLeg,bones.rightLowerLeg,bones.leftFoot,bones.rightFoot,
    ...profile.chains.map(p=>p.chain[Math.min(2,p.chain.length-1)])];
  const lastSupports=supports.map(()=>vec());
  let age=Infinity,lastSeat=-1;
  function update(seated,dt=0){
    if(!panels.length)return;
    vrm.scene.updateMatrixWorld(true);
    worldInverse.copy(vrm.scene.matrixWorld).invert();
    hips.setFromMatrixPosition(bones.hips.matrixWorld).applyMatrix4(worldInverse);
    // Between two sub-pixel contact corrections the GPU continues skinning the
    // garment on every frame. Recompute immediately on a posture/limb change.
    age+=dt;
    const stable=seated<.002 || seated>.998;
    if(dt>0 && stable && Math.abs(lastSeat-seated)<.001 && age<.085 &&
       supports.every((bone,i)=>from.setFromMatrixPosition(bone.matrixWorld).applyMatrix4(worldInverse)
         .distanceToSquared(lastSupports[i])<(height*.0013)**2))return;
    supports.forEach((bone,i)=>lastSupports[i].setFromMatrixPosition(bone.matrixWorld).applyMatrix4(worldInverse));
    age=0;lastSeat=seated;
    let kneeFront=-Infinity,kneeX=0;
    for(const side of ['left','right']){
      knee.setFromMatrixPosition(bones[side+'LowerLeg'].matrixWorld).applyMatrix4(worldInverse);
      kneeFront=Math.max(kneeFront,knee.z-hips.z);
      kneeX+=(knee.x-hips.x)*.5;
    }
    drapeLining(seated,kneeFront,kneeX);
    for(const ball of spheres){
      from.setFromMatrixPosition(ball.a.matrixWorld);to.setFromMatrixPosition(ball.b.matrixWorld);
      ball.p.copy(from).lerp(to,ball.t).applyMatrix4(worldInverse);
    }
    for(const {bone,inverse,value} of skinMatrices.values()){
      value.multiplyMatrices(worldInverse,bone.matrixWorld).multiply(inverse);
    }
    for(const {influences,skin,unskin} of blends){
      const e=skin.elements;e.fill(0);
      for(const [m,w] of influences){
        const a=m.elements;
        for(let k=0;k<16;k++)e[k]+=a[k]*w;
      }
      unskin.copy(skin).invert();
    }
    for(const {vertices,layer} of panels){
      for(const {bind,rest,p,blend,cut} of vertices.values()){
        p.copy(bind).applyMatrix4(blend.skin);
        if(seated>.00001){
          const {advance,frontal,fold,back,lapWeight,waistWeight}=cut;
          // Travel over the lap to the kneecap, then fall below its front edge.
          resting.x=hips.x+rest.x*(1-advance*.12)-height*.027*advance*frontal;
          const lip=kneeFront+height*.046+layer;
          resting.z=hips.z+rest.z+(lip-rest.z)*advance*frontal;
          const hem=Math.min(0,rest.y+height*.18);
          const lap=height*(.046-.17*fold)+hem+layer;
          resting.y=hips.y+rest.y+(lap-rest.y)*frontal*lapWeight;
          // Behind the hips the seat supports the fabric at the sitting plane.
          resting.y+=back*Math.max(0,hips.y-height*.095-resting.y);
          resting.z+=(hips.z-height*.080-resting.z)*back*advance*.76;
          p.lerp(resting,seated*waistWeight);
        }
      }
    }
    // Relax stretched seams before re-projecting onto the legs. Anchor the
    // waist, and allow more travel toward the free hem.
    for(let pass=0;pass<(seated>.005?6:1);pass++){
      if(seated>.005){
        for(const {a,b,length} of edges){
          span.subVectors(b.p,a.p);
          const d=span.length(),w=a.mobility+b.mobility;
          if(d<=length*1.12 || w===0)continue;
          span.multiplyScalar(seated*.82*(d-length*1.12)/(w*d));
          a.p.addScaledVector(span,a.mobility);
          b.p.addScaledVector(span,-b.mobility);
        }
      }
      for(const {p,layer} of surfaceNodes.values()){
        // Keep the apron above the thighs; near its falling hem it goes
        // around the front of the knee instead of snapping back onto the lap.
        for(const {p:s,r} of spheres){
          const dx=p.x-s.x,dy=p.y-s.y,dz=p.z-s.z;
          const radius=r+layer+height*.004;
          if(Math.abs(dx)>=radius || Math.abs(dy)>=radius || Math.abs(dz)>=radius)continue;
          const d2=dx*dx+dy*dy+dz*dz;
          if(d2>=radius*radius)continue;
          if(seated>.5 && p.z>hips.z+.055*height && dy>=0 && dz<radius*.65){
            p.y=s.y+Math.sqrt(Math.max(0,radius*radius-dx*dx-dz*dz));
          }else{
            const push=radius/Math.max(.0001,Math.sqrt(d2))-1;
            p.x+=dx*push;p.y+=dy*push;p.z+=dz*push;
          }
        }
      }
    }
    for(const {vertices,mesh,bindInverse} of panels){
      const pos=mesh.geometry.attributes.position;
      for(const {id,p,blend} of vertices.values()){
        // Map the contact correction back through this vertex's skin transform.
        // UVs, seams and the original VRM asset remain intact.
        corrected.copy(p).applyMatrix4(blend.unskin).applyMatrix4(bindInverse);
        pos.setXYZ(id,corrected.x,corrected.y,corrected.z);
      }
      pos.needsUpdate=true;
    }
    for(const grid of Object.values(bins)){
      for(const list of grid.values()){list.length=0;pool.push(list);}
      grid.clear();
    }
    for(const tri of triangles){
      indexTriangle(tri,'x','y','z');
      indexTriangle(tri,'y','x','z');
      indexTriangle(tri,'z','y','x');
    }
  }
  function surface(p,axis,side){
    const u=axis==='y'?p.x:p.y,v=axis==='z'?p.x:p.z;
    const triangles=bins[axis].get(cell(u)*8192+cell(v));
    return triangles?outerSurface(p,axis,side,triangles):-Infinity;
  }
  return {update,surface,enabled:panels.length>0};
}

function outerSurface(p,axis,side,triangles){
  const depth=axis==='z'?'x':'z', h=axis==='y'?'x':'y';
  const z=p[depth],q=p[h];
  let outer=-Infinity;
  for(const [a,b,c] of triangles){
    if(z<Math.min(a[depth],b[depth],c[depth])||z>Math.max(a[depth],b[depth],c[depth])||
       q<Math.min(a[h],b[h],c[h])||q>Math.max(a[h],b[h],c[h]))continue;
    const u1=b[h]-a[h],u2=c[h]-a[h],v1=b[depth]-a[depth],v2=c[depth]-a[depth];
    const det=u1*v2-u2*v1;
    if(Math.abs(det)<1e-10)continue;
    const u=((q-a[h])*v2-(z-a[depth])*u2)/det,v=((z-a[depth])*u1-(q-a[h])*v1)/det;
    if(u>=0&&v>=0&&u+v<=1)outer=Math.max(outer,side*(a[axis]+u*(b[axis]-a[axis])+v*(c[axis]-a[axis])));
  }
  return outer;
}
