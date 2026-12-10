'use strict';

// Prop geometry and choreography use fractions of the avatar's standing height.
// A moving chest anchor keeps the same grips when Runa bends or sits on a ledge.
// The local XY plane is the center glass. Each side display is hinged about
// its inner vertical edge and wraps back in Z toward the person at the keys.
function workstationCorners(T){
  const halfWidth=.129,halfHeight=.0765,gap=.008,angle=.61;
  const local={};
  for(const [bay,side] of [['research',-1],['center',0],['image',1]]){
    local[bay]=[];
    for(const [u,v] of [[-1,1],[1,1],[1,-1],[-1,-1]]){
      const offset=(1+u*side)*halfWidth;
      const x=side?side*(halfWidth+gap+offset*Math.cos(angle)):u*halfWidth;
      const z=side?offset*Math.sin(angle):0;
      local[bay].push(new T.Vector3(x,v*halfHeight,z));
    }
  }
  return local;
}

function createWorkstationProjection(T,camera,local=workstationCorners(T)){
  const pixels=Object.fromEntries(Object.keys(local).map(bay=>[bay,local[bay].map(()=>[0,0])]));
  const point=new T.Vector3();
  return (surface,width,height)=>{
    surface.updateWorldMatrix(true,false);
    camera.updateMatrixWorld();
    for(const bay of ['research','center','image']){
      for(let i=0;i<4;i++){
        point.copy(local[bay][i]).applyMatrix4(surface.matrixWorld).project(camera);
        pixels[bay][i][0]=(1+point.x)*width/2;
        pixels[bay][i][1]=(1-point.y)*height/2;
      }
    }
    return pixels;
  };
}

function createWorkProps(T,vrm,bones,height,camera=null,{screenActivities=true}={}) {
  const vec=()=>new T.Vector3();
  const group=name=>{const node=new T.Scene();node.name=name;return node;};
  const root=group('Runa work props');
  root.scale.setScalar(height);
  const cardAnchor=group('Display anchor');
  root.add(cardAnchor);
  const tau=Math.PI*2;
  const clamp=x=>Math.max(0,Math.min(1,x));
  const ramp=(t,a,b)=>{const u=clamp((t-a)/(b-a));return u*u*(3-2*u);};
  const mix=(a,b,t)=>a+(b-a)*t;

  // Bake each rigid part into a single vertex-colored mesh. The desktop Three
  // bundle ships BufferGeometry and unlit materials, also used by the skirt.
  const colors=new Map();
  function builder() {
    const positions=[],rgb=[];
    function triangle(a,b,c,hex){
      if(!colors.has(hex)){
        const linear=n=>{const s=n/255;return s<=.04045?s/12.92:((s+.055)/1.055)**2.4;};
        colors.set(hex,[linear((hex>>16)&255),linear((hex>>8)&255),linear(hex&255)]);
      }
      positions.push(...a,...b,...c);
      const color=colors.get(hex);rgb.push(...color,...color,...color);
    }
    function quad(a,b,c,d,hex){triangle(a,b,c,hex);triangle(a,c,d,hex);}
    function box(x,y,z,w,h,d,face,edge=face){
      const l=x-w/2,r=x+w/2,b=y-h/2,t=y+h/2,k=z-d/2,f=z+d/2;
      quad([l,b,k],[r,b,k],[r,t,k],[l,t,k],edge);
      quad([l,t,k],[r,t,k],[r,t,f],[l,t,f],edge);
      quad([l,b,f],[r,b,f],[r,b,k],[l,b,k],edge);
      quad([l,b,k],[l,b,f],[l,t,f],[l,t,k],edge);
      quad([r,b,f],[r,b,k],[r,t,k],[r,t,f],edge);
      quad([l,b,f],[r,b,f],[r,t,f],[l,t,f],face);
    }
    function arc(x,y,z,r,w,start,end,hex,steps=32){
      function point(a,b){return [x+Math.cos(a)*b,y+Math.sin(a)*b,z];}
      for(let i=0;i<steps;i++){
        const a=mix(start,end,i/steps),b=mix(start,end,(i+1)/steps);
        quad(point(a,r-w),point(a,r),point(b,r),point(b,r-w),hex);
      }
    }
    function bar(ax,ay,bx,by,z,width,hex){
      const length=Math.hypot(bx-ax,by-ay),x=(by-ay)*width/(length*2),y=(ax-bx)*width/(length*2);
      quad([ax-x,ay-y,z],[ax+x,ay+y,z],[bx+x,by+y,z],[bx-x,by-y,z],hex);
    }
    function plate(x,y,z,w,h,d,cut,face,bevel,side){
      const loop=(inset,level)=>{
        const a=w/2-inset,b=h/2-inset,c=Math.min(cut,a*.5,b*.5);
        return [[a-c,b],[-a+c,b],[-a,b-c],[-a,-b+c],[-a+c,-b],[a-c,-b],[a,-b+c],[a,b-c]]
          .map(([u,v])=>[x+u,y+v,level]);
      };
      const bottom=loop(0,z),rim=loop(0,z+d*.6),top=loop(d*.28,z+d);
      for(let i=0;i<8;i++){
        const j=(i+1)%8;
        quad(bottom[i],bottom[j],rim[j],rim[i],side);
        quad(rim[i],rim[j],top[j],top[i],bevel);
        triangle([x,y,z+d],top[i],top[j],face);
        triangle([x,y,z],bottom[j],bottom[i],side);
      }
    }
    function star(x,y,z,r,hex){
      for(let i=0;i<4;i++){
        const a=i*Math.PI/2,tip=[x+r*Math.cos(a),y+r*Math.sin(a),z];
        const notch=v=>[x+.27*r*Math.cos(v),y+.27*r*Math.sin(v),z];
        quad([x,y,z],notch(a-.7854),tip,notch(a+.7854),hex);
      }
    }
    function mesh(name,opacity=1){
      const geo=new T.BufferGeometry();
      geo.setAttribute('position',new T.Float32BufferAttribute(positions,3));
      geo.setAttribute('color',new T.Float32BufferAttribute(rgb,3));
      const mat=new T.MeshBasicMaterial({vertexColors:true,side:T.DoubleSide,transparent:opacity<1,opacity,depthWrite:opacity===1});
      const result=new T.Mesh(geo,mat);result.name=name;return result;
    }
    return {triangle,quad,box,arc,bar,plate,star,mesh};
  }
  const teal=0x38dcc9,gold=0xf5c873,ink=0x34304b;
  const book=group('Field journal');
  const leaves=[];
  for(const s of [-1,1]){
    const b=builder();
    b.plate(s*.041,0,-.005,.084,.112,.011,.006,0x614869,0xb08a70,0x34304c);
    // The reader sees the pages; the viewer sees the bound outside cover.
    b.box(s*.041,0,-.0055,.067,.095,.0015,0x462f58,0x462f58);
    for(const y of [-.047,.047]){
      b.bar(s*.009,y,s*.073,y,-.0066,.0018,gold);
      b.triangle([s*.081,y*1.14,-.0069],[s*.066,y*1.14,-.0069],[s*.081,y*.82,-.0069],0xf4c580);
    }
    b.bar(s*.073,-.047,s*.073,.047,-.0066,.0018,0xc99572);
    if(s>0){
      b.arc(.041,.005,-.007,.023,.0022,0,tau,0xecc684);
      b.arc(.041,.005,-.007,.018,.0014,.20,4.90,0xa790c4);
      b.star(.041,.005,-.008,.019,0xffdc92);
      b.star(.041,.005,-.0085,.007,0x9adde2);
      for(const y of [-.031,.037])b.star(.041,y,-.007,.004,gold);
    }else{
      const stars=[[-.062,-.026],[-.045,.008],[-.025,-.002],[-.018,.027]];
      for(let i=1;i<stars.length;i++)b.bar(...stars[i-1],...stars[i],-.0068,.0015,0xbba2bc);
      for(const [x,y] of stars)b.star(x,y,-.0072,.0048,0xffda99);
    }
    b.box(s*.0405,.001,.008,.077,.102,.008,0xe2c69a,0xb49975);
    b.box(s*.0405,.002,.013,.076,.099,.003,s<0?0xffe6bc:0xfff0cc,0xeed6aa);
    // Gold corner protectors and red ribbon are readable in silhouette.
    for(const end of [-1,1])b.triangle([s*.083,end*.055,.006],[s*.071,end*.055,.006],[s*.083,end*.043,.006],gold);
    if(s<0){
      b.box(-.041,.033,.015,.047,.004,.001,0x806252);
      for(let i=0;i<5;i++){
        const width=[.058,.050,.055,.039,.047][i];
        b.box(-.067+width/2,.017-i*.010,.015,width,.0025,.001,0xb59c78);
      }
    }else{
      b.arc(.042,.014,.0154,.020,.0017,0,tau,0xb78b4f);
      for(let i=0;i<4;i++){
        const a=i*Math.PI/2+.24;
        b.triangle([.042,.014,.016],[.042+.016*Math.cos(a),.014+.016*Math.sin(a),.016],[.042+.005*Math.cos(a+1.4),.014+.005*Math.sin(a+1.4),.016],i%2?0xa48959:0x699588);
      }
      b.box(.042,-.021,.015,.048,.0025,.001,0xb59c78);
      b.box(.036,-.032,.015,.035,.0025,.001,0xb59c78);

    }
    const leaf=b.mesh('Bound leaves');leaves.push(leaf);book.add(leaf);
  }
  const binding=builder();binding.box(0,0,-.002,.010,.112,.014,0x705065,0x523647);
  for(const y of [-.043,-.034,.034,.043])binding.box(0,y,-.003,.012,.003,.016,gold,0xb78759);
  binding.quad([.003,-.047,-.003],[.011,-.047,-.003],[.015,-.074,-.003],[.010,-.070,-.003],0xb85b76);
  book.add(binding.mesh('Spine'));
  const ribbon=builder();
  ribbon.quad([-.004,-.039,.016],[.004,-.039,.016],[.004,-.065,.016],[-.004,-.060,.016],0xbc5865);
  const bookmark=ribbon.mesh('Bookmark');leaves[1].add(bookmark);
  const readingPositions=new Map();
  let context='preview',requestedContext=context,side=1,requestedSide=1,readTime=0;
  let scale=1,requestedCompact=false;
  function savePage(){
    if(active!=='research')return;
    readingPositions.delete(context);
    readingPositions.set(context,readTime);
    if(readingPositions.size>64)readingPositions.delete(readingPositions.keys().next().value);
  }


  const lens=group('Pocket magnifier'),rim=builder(),glass=builder();
  const cx=.037,cy=.043,radius=.035;
  rim.bar(-.004,-.006,.019,.023,0,.014,ink);
  rim.bar(-.003,-.005,.014,.016,.001,.009,0x4c7982);
  rim.bar(.011,.013,.019,.023,.002,.010,gold);
  rim.arc(cx,cy,0,radius,.007,0,tau,ink);
  rim.arc(cx,cy,.001,radius-.001,.0035,0,tau,0xb58a52);
  rim.arc(cx,cy,.002,radius-.001,.0026,.20,2.50,0xffdea1);
  rim.arc(cx,cy,.002,radius-.006,.0014,0,tau,0x85e1d6);
  rim.arc(cx,cy,.003,radius-.010,.0025,.91,2.42,0xe3fff9,15);
  glass.arc(cx,cy,0,radius-.006,radius-.006,0,tau,0x88f3e5);
  lens.add(rim.mesh('Enamel and brass'),glass.mesh('Tinted glass',.21));

  // Every key rests flush with its surroundings. Four sloping faces
  // connect its moving center to the stationary sheet as a finger presses.
  const keyPitch=.0165,rowPitch=.020,restZ=.0112,keyTravel=.0055;
  const keyX=col=>(col-5.5)*keyPitch;
  const keyY=row=>-.031+row*rowPitch;
  const points=[],indices=[],keyTops=[];
  function ring(x,y,halfX,halfY){
    const first=points.length/3;
    for(const [sx,sy] of [[-1,-1],[1,-1],[1,1],[-1,1]]){
      points.push(x+sx*halfX,y+sy*halfY,restZ);
    }
    return first;
  }
  function fillRing(first){
    indices.push(first,first+1,first+2,first,first+2,first+3);
  }
  function addKey(col,row,span=1){
    const x=keyX(col+(span-1)/2),y=keyY(row),w=keyPitch*span/2,h=rowPitch/2;
    const outer=ring(x,y,w,h),inner=ring(x,y,w-.0018,h-.0023);
    for(let i=0;i<4;i++){
      const next=(i+1)%4;
      indices.push(outer+i,outer+next,inner+next,outer+i,inner+next,inner+i);
    }
    fillRing(inner);
    keyTops.push({x,y,w,h,inner,id:keyTops.length,depth:0});
  }
  for(let row=0;row<3;row++)for(let col=0;col<12;col++)addKey(col,row);
  addKey(0,3,2);addKey(2,3,2);addKey(4,3,5);addKey(9,3,3);
  // A narrow border shares the exact plane of the unpressed key faces.
  const gridHalf=6*keyPitch;
  for(const sign of [-1,1])fillRing(ring(sign*(.108+gridHalf)/2,-.001,(.108-gridHalf)/2,.046));
  fillRing(ring(0,-.044,gridHalf,.003));
  fillRing(ring(0,.042,gridHalf,.003));
  const keyboardGeometry=new T.BufferGeometry();
  const keyVertices=new T.Float32BufferAttribute(points,3);
  keyboardGeometry.setAttribute('position',keyVertices);keyboardGeometry.setIndex(indices);
  const keyMaterial=new T.ShaderMaterial({
    transparent:true,depthWrite:false,side:T.DoubleSide,
    uniforms:{reveal:{value:0}},
    vertexShader:`
      varying vec2 keyPosition;
      void main(){
        keyPosition=position.xy;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      varying vec2 keyPosition;
      uniform float reveal;
      float roundedBox(vec2 p,vec2 halfSize,float radius){
        vec2 q=abs(p)-halfSize+radius;
        return length(max(q,0.))+min(max(q.x,q.y),0.)-radius;
      }
      void main(){
        vec2 cell=floor((keyPosition-vec2(-.099,-.041))/vec2(.0165,.020));
        float columns=1.,cx=cell.x;
        if(cell.y>2.5){
          if(cell.x<2.){columns=2.;cx=.5;}
          else if(cell.x<4.){columns=2.;cx=2.5;}
          else if(cell.x<9.){columns=5.;cx=6.;}
          else{columns=3.;cx=10.;}
        }
        vec2 center=vec2((cx-5.5)*.0165,-.031+cell.y*.020);
        vec2 local=keyPosition-center;
        float glass=roundedBox(keyPosition,vec2(.108,.046),.004);
        vec2 pixel=fwidth(keyPosition);
        float aa=max(.00020,.46*max(pixel.x,pixel.y));
        float coverage=1.-smoothstep(-aa,aa,glass);
        if(coverage<=0.)discard;
        float outline=0.,face=0.;
        if(cell.x>=0. && cell.x<12. && cell.y>=0. && cell.y<4.){
          float ink=roundedBox(local,vec2(.00825*columns-.0018,.0077),.0014);
          face=1.-smoothstep(-aa,aa,ink);
          outline=1.-smoothstep(.00035,.0011+aa,abs(ink));
        }
        float rim=smoothstep(-.0025,-.0006,glass);
        vec3 base=vec3(.29,.30,.32),etch=vec3(.81,.82,.83);
        float density=gl_FrontFacing?.56:.35;
        vec3 color=mix(base,etch,.16*face+density*outline+.33*rim);
        gl_FragColor=vec4(color,coverage*reveal*(.44+.09*face+.22*outline+.14*rim));
      }`
  });
  const board=new T.Mesh(keyboardGeometry,keyMaterial);
  board.name='Portable keyboard';
  const handDepths=[new Float32Array(keyTops.length),new Float32Array(keyTops.length)];
  const handStroke=[0,0];
  function cellAt(x,y){
    const col=Math.floor((x+.099)/keyPitch),row=Math.floor((y+.041)/rowPitch);
    if(col<0 || col>=12 || row<0 || row>=4)return null;
    const id=row<3?row*12+col:36+(col<2?0:col<4?1:col<9?2:3);
    return keyTops[id];
  }
  function travelFraction(k,x,y){
    return clamp(Math.min((k.w-Math.abs(x-k.x))/.0018,(k.h-Math.abs(y-k.y))/.0023));
  }
  function updateKeys(){
    let changed=false;
    for(const k of keyTops){
      const depth=Math.max(handDepths[0][k.id],handDepths[1][k.id]);
      if(depth===k.depth)continue;
      k.depth=depth;changed=true;
      for(let i=0;i<4;i++)keyVertices.setZ(k.inner+i,restZ-depth);
    }
    if(changed)keyVertices.needsUpdate=true;
  }
  function pressKey(hand,id,pressure){
    handStroke[hand]=pressure;
    handDepths[hand].fill(0);
    handDepths[hand][id]=keyTravel*pressure;
  }
  board.userData.contactHeight=(x,y)=>{
    const k=cellAt(x,y);
    return k?restZ-k.depth*travelFraction(k,x,y):restZ;
  };
  // Resolve the final keystroke against the skinned hand on this particular
  // VRM. Finger length and curl can place the pad on a neighboring key.
  board.userData.startContact=hand=>handDepths[hand].fill(0);
  board.userData.touchKey=(hand,p)=>{
    const k=cellAt(p.x,p.y);
    if(!k || !handStroke[hand] || p.z>=restZ+.0011)return p.z-restZ;
    const fraction=travelFraction(k,p.x,p.y);
    if(fraction<=0)return p.z-restZ;
    const depth=Math.min(keyTravel*handStroke[hand],(restZ+.0011-p.z)/fraction);
    handDepths[hand][k.id]=Math.max(handDepths[hand][k.id],depth);
    return p.z-restZ+depth*fraction;
  };
  board.userData.updateKeys=updateKeys;

  // Keep the terminal, its lettering and its rear casing in the VRM depth pass.
  const readout=new T.Mesh(new T.PlaneGeometry(.258,.153),new T.MeshBasicMaterial({
    transparent:true,depthWrite:false
  }));
  readout.name='Floating terminal';
  readout.renderOrder=2;
  const rear=new T.Mesh(readout.geometry,new T.MeshBasicMaterial({transparent:true,depthWrite:false,alphaTest:.02,color:0x667187}));
  rear.name='Terminal rear glass';rear.renderOrder=2;
  rear.rotation.y=Math.PI;rear.position.z=-.001;
  const lettering=new T.Mesh(readout.geometry,new T.MeshBasicMaterial({transparent:true,depthWrite:false,alphaTest:.02}));
  lettering.name='Terminal lettering';
  lettering.position.z=.0004;lettering.renderOrder=3;lettering.visible=false;
  // A double-sided transparent display needs its own reading direction on each face.
  const reverseLetters=new T.Mesh(readout.geometry,lettering.material);
  reverseLetters.name='Terminal outward lettering';
  reverseLetters.position.z=.0004;reverseLetters.renderOrder=3;reverseLetters.visible=false;
  rear.add(reverseLetters);
  readout.add(rear,lettering);
  const terminalTextures=[];
  const texWidth=640,texHeight=380;
  function textureSurface(mesh){
    const bitmap=document.createElement('canvas');
    bitmap.width=texWidth;bitmap.height=texHeight;
    const texture=new T.CanvasTexture(bitmap);
    texture.colorSpace=T.SRGBColorSpace;
    terminalTextures.push(texture);
    mesh.material.map=texture;mesh.material.toneMapped=false;
    return bitmap.getContext('2d');
  }
  let letters=null,lastLine=null,lastHistory=null,lastScroll=null;
  if(camera && typeof document!=='undefined'){
    const w=texWidth,h=texHeight;
    const c=textureSurface(readout);
    const tint=c.createLinearGradient(0,0,w*.35,h);
    tint.addColorStop(0,'rgba(63,73,91,.46)');
    tint.addColorStop(.52,'rgba(28,37,54,.34)');
    tint.addColorStop(1,'rgba(14,22,37,.42)');
    c.beginPath();c.roundRect(2,2,w-4,h-4,32);
    c.fillStyle=tint;c.fill();
    c.strokeStyle='rgba(186,207,236,.68)';c.lineWidth=2.6;c.stroke();
    c.fillStyle='rgba(202,220,243,.33)';c.fillRect(30,h-25,w-60,2);
    const casing=textureSurface(rear);
    rear.material.color.setHex(0xffffff);
    const metal=casing.createLinearGradient(0,0,w,h);
    metal.addColorStop(0,'rgba(63,73,91,.46)');metal.addColorStop(.6,'rgba(28,37,54,.34)');metal.addColorStop(1,'rgba(14,22,37,.42)');
    casing.beginPath();casing.roundRect(2,2,w-4,h-4,32);
    casing.fillStyle=metal;casing.fill();
    casing.lineWidth=4;casing.strokeStyle='rgba(167,180,201,.57)';casing.stroke();
    casing.beginPath();casing.roundRect(w*.39,h*.84,w*.22,5,2);
    casing.fillStyle='rgba(157,166,182,.48)';casing.fill();
    letters=textureSurface(lettering);
    lettering.material.map.anisotropy=4;
  }
  function terminalText(caption,facing){
    lettering.visible=Boolean(facing>.08 && caption && letters);
    reverseLetters.visible=Boolean(facing<-.08 && caption && letters);
    if(!lettering.visible && !reverseLetters.visible)return;
    const {line,history=[],retiring,scroll=1}=caption;
    if(line===lastLine && history===lastHistory && scroll===lastScroll)return;
    lastLine=line;lastHistory=history;lastScroll=scroll;
    letters.clearRect(0,0,texWidth,texHeight);
    function row(value,y){
      if(!value)return;
      letters.font='bold 42px monospace';letters.fillStyle='#fff';
      const inset=18;
      const available=texWidth-2*inset;
      let text=value;
      if(letters.measureText(text).width>available){
        let end=0;
        while(end<value.length && letters.measureText(value.slice(0,end+1)+'…').width<=available)end++;
        text=value.slice(0,end)+'…';
      }
      letters.strokeStyle='rgba(8,12,20,.96)';letters.lineWidth=4;letters.lineJoin='round';
      letters.strokeText(text,inset,y);
      letters.fillText(text,inset,y);
    }
    const eased=scroll*scroll*(3-2*scroll);
    const shift=retiring?42*(1-eased):0;
    letters.save();
    letters.beginPath();letters.rect(16,12,texWidth-32,texHeight-32);letters.clip();
    if(retiring){
      letters.globalAlpha=.90*(1-eased);
      row(retiring,46-42*eased);
    }
    history.forEach((entry,index)=>{
      letters.globalAlpha=.90+.10*(index+1)/history.length;
      row(entry,46+shift+index*42);
    });
    letters.globalAlpha=1;
    row(line,46+shift+history.length*42);
    letters.restore();
    lettering.material.map.needsUpdate=true;
  }

  const canvas=group('Floating canvas'),wood=builder();
  wood.plate(0,0,-.005,.183,.143,.008,.006,0xebcb93,0xffddb1,0x76505b);
  wood.plate(0,0,.003,.170,.130,.002,.003,0xf5ebd7,0xf9eedc,0x987b6f);
  canvas.add(wood.mesh('Linen and gilt stretcher'));
  const paths=[
    [[-.074,-.021],[-.045,.019],[-.028,-.001],[-.005,.032],[.033,-.020],[.053,-.007],[.074,-.021]],
    Array.from({length:15},(_,i)=>[.042+.013*Math.cos(tau*i/14),.030+.013*Math.sin(tau*i/14)]),
    [[-.073,-.031],[-.047,-.021],[-.014,-.029],[.017,-.015],[.041,-.020],[.075,-.030]],
    [[-.056,-.042],[-.026,-.036],[-.005,-.040],[.015,-.034],[.049,-.039]],
  ];
  paths.push(
    [[-.073,.037],[-.059,.037],[-.050,.042],[-.033,.041]],
    [[-.048,.014],[-.042,.006],[-.038,.009],[-.028,-.001]],
    [[.009,.013],[.017,.008],[.022,.010],[.031,-.010]],
    [[.051,-.037],[.060,-.035],[.068,-.037],[.075,-.036]],
  );
  const palettes=[
    [0x4c838c,0xd78c4a,0x816399,0x60ada8,0x8db6bc,0x67989b,0x697f99,0x639f9a],
    [0x6a779d,0xe9aa58,0xb77b85,0x668eb5,0xc0989f,0x9b839f,0x82759b,0xb182a1],
    [0x437d74,0xbc845c,0x687bac,0x78a396,0xb5b39a,0x759273,0x5d948e,0x68a1ac],
  ];
  const paintLines=paths.map((points,i)=>{
    const b=builder();
    for(let j=1;j<points.length;j++)b.bar(...points[j-1],...points[j],.006+i*.0002,i<4?.0048:.0032,0xffffff);
    const fresh=b.mesh('Wet brush stroke');
    const dry=fresh.clone();
    dry.name='Previous layer';dry.material=fresh.material.clone();
    dry.geometry=fresh.geometry.clone();fresh.position.z=.00015;
    canvas.add(dry,fresh);return {dry,fresh};
  });
  // A small folded wiping cloth hangs over the lower corner of the stretcher.
  const linen=builder();
  linen.quad([-.023,-.014,.002],[.018,-.016,.002],[.023,.014,.002],[-.021,.016,.002],0xffe6cc);
  linen.bar(-.021,-.009,.018,-.011,.003,.0024,0xc7938a);
  linen.bar(-.015,.009,.009,.001,.004,.004,0x68a6a4);
  const wipeCloth=linen.mesh('Folded wiping cloth');
  wipeCloth.position.set(.079,-.061,.012);canvas.add(wipeCloth);
  const brush=group('Paintbrush'),handle=builder();
  handle.bar(.079,-.090,-.014,.018,0,.009,0x7d405a);
  handle.bar(.079,-.090,.065,-.076,.001,.008,0xe9b877);
  handle.star(.080,-.091,.002,.006,0xffd77e);
  handle.bar(-.005,.007,-.014,.019,.001,.008,0xf1c782);
  handle.triangle([-.018,.015,.002],[-.010,.022,.002],[-.028,.034,.002],0x50898c);
  brush.add(handle.mesh('Lacquered handle and bristles'));
  const brushSlip=!screenActivities && camera ? createBrushSlip(T,root,brush,bones,height,camera) : null;
  const flashShape=builder();flashShape.star(0,0,0,.025,0xffdd85);
  flashShape.star(.026,.013,0,.008,0xaff4e4);
  const flash=flashShape.mesh('Snap sparkle');
  const photo=group('Instant photograph'),paper=builder();
  paper.plate(0,0,-.003,.131,.147,.004,.004,0xf8e8d1,0xc9a98e,0x987d85);
  paper.box(0,.009,.002,.114,.111,.001,0x64618f);
  paper.arc(.026,.034,.003,.014,.014,0,tau,0xffce88);
  paper.triangle([-.057,-.045,.004],[-.024,.019,.004],[.032,-.045,.004],0x94c2b9);
  paper.triangle([-.033,-.045,.005],[.013,.003,.005],[.057,-.045,.005],0x46787e);
  paper.bar(-.041,-.061,-.008,-.061,.003,.002,0xb79aa4);
  photo.add(paper.mesh('Landscape print'));

  const portal=group('Pocket portal'),swirl=builder(),stars=builder(),well=builder();
  well.arc(0,0,-.002,.063,.063,0,tau,0x393053);
  swirl.arc(0,0,0,.065,.008,0,tau,0x705ca1);
  swirl.arc(0,0,.001,.060,.0028,0,tau,0xaef8e2);
  for(let j=0;j<3;j++){
    const start=j*tau/3;
    swirl.arc(0,0,.001,.069,.0043,start,start+1.16,j===1?gold:teal,14);
    for(let i=0;i<20;i++){
      const aa=start+i*.086,ab=aa+.086,ra=.012+i*.0018,rb=ra+.0018;
      swirl.bar(Math.cos(aa)*ra,Math.sin(aa)*ra,Math.cos(ab)*rb,Math.sin(ab)*rb,.002,.0012+i*.0001,j===1?0xb3a0d8:0x6ab4bc);
    }
    const a=start+.31,x=Math.cos(a)*.078,y=Math.sin(a)*.078;
    stars.quad([x-.003,y,.004],[x,y+.006,.004],[x+.003,y,.004],[x,y-.006,.004],j===1?gold:0xc2fff2);
  }
  const orbit=group('Spinning rim'),sparks=stars.mesh('Orbiting glints');
  orbit.add(swirl.mesh('Spirals'));portal.add(well.mesh('Aperture',.58),orbit,sparks);
  const glint=builder();
  glint.star(0,0,.001,.012,0xf5c873);
  glint.star(0,0,.002,.0065,0xfffae7);
  const departingSpark=glint.mesh('Departing portal spark');
  root.add(book,lens,board,readout,portal,canvas,brush,flash,photo,departingSpark);

  const hand=()=>({wrist:vec(),facing:vec(),thumb:vec(),weight:0,curl:0,point:0,tap:0,pad:0,indexPad:0,fist:0});
  const frame={marks:[0,0,0,0],kind:null,weight:0,left:hand(),right:hand(),look:vec(),operating:false};
  const lensHand=hand(), leftHand=frame.left, rightHand=frame.right;
  const portalEntry=new T.Vector3(.213,.018,.105);
  const anchor=vec(),source=vec(),destination=vec(),temp=vec();
  const gaze=vec(),press=vec();
  let requested=null,active=null,time=0,clock=0,workingTime=0,ideaTime=0;
  let heldFinish=null,releaseTime=0;
  let typingGlance=0,typingPause=0,usedPortal=false,sparkTime=0;
  const deskAnchor=vec();
  let anchored=false;
  const brushPivot=vec();
  const duration={research:screenActivities ? .22 : 2.85,code:2.05,computer:.48,paint:screenActivities?.22:2.28,inspect_image:screenActivities?.22:.94,think:1.04};
  function localPoint(node,x,y,z,out){
    return out.set(x,y,z).multiply(node.scale).applyQuaternion(node.quaternion).add(node.position);
  }
  function place(object,t,start,end,arc){
    object.visible=t>.001;
    object.scale.setScalar(mix(.08,1,t));
    object.position.lerpVectors(start,end,t);
    object.position.y+=arc*Math.sin(Math.PI*t);
  }
  function aperture(x,y,z,size){
    portal.visible=size>.005;
    // The entrance faces the reaching arm. Its near rim meets the palm
    // while the forearm remains on the outside of the aperture.
    portal.position.set(x+.006,y,z-.012);
    portal.scale.set(size,size*.80,size);portal.rotation.set(-.21,-.85,.10);
    orbit.rotation.z=clock*2.7;sparks.rotation.z=-clock*1.6;
  }
  function grip(h,object,x,y,z,reach,facing,thumb,curl){
    localPoint(object,x,y,z,h.wrist);
    h.facing.set(...facing).normalize();h.thumb.set(...thumb).normalize();h.weight=reach;h.curl=curl;h.pad=1;
  }
  function research(t,seated,finish){
    const age=finish?.age||0,weight=finish?.weight??1;
    const reveal=finish?.value==='found'?weight*ramp(age,.27,.87)*(1-ramp(age,1.35,1.82)):0;
    const returnLens=finish?.value==='found'?weight*ramp(age,0,.36)*(1-ramp(age,1.78,2.13)):0;
    const lower=finish?.value==='empty'?weight*ramp(age,.05,.54)*(1-ramp(age,1.35,1.92)):0;
    const stowing=usedPortal && !matchesRequest();
    const layTime=stowing?1.98-t:0;
    const touch=ramp(layTime,0,.19)*(1-ramp(layTime,.57,.81));
    const lay=ramp(layTime,.19,.56),arc=Math.sin(Math.PI*lay);
    const first=ramp(t,.48,1.24),second=ramp(t,1.98,2.68);
    const handoff=ramp(t,1.39,1.90),open=ramp(t,0,.33)*(1-ramp(t,2.59,2.85));
    aperture(portalEntry.x,portalEntry.y,portalEntry.z,open);
    // The near hand fetches both items. The far hand takes the book
    // before the near hand goes back into the aperture for the magnifier.
    source.copy(portalEntry);destination.set(-.018,-.016,.140);
    if(seated){
      let kneeY=-Infinity;
      for(const knee of [bones.leftLowerLeg,bones.rightLowerLeg]){
        kneeY=Math.max(kneeY,vrm.scene.worldToLocal(knee.getWorldPosition(temp)).y);
      }
      destination.y=mix(destination.y,Math.max(-.15,(kneeY-anchor.y)/height+.080),seated);
      destination.z+=.040*seated;
    }
    destination.x-=.056*reveal;
    destination.y+=.058*reveal;
    destination.z-=.007*reveal;
    const page=Math.floor(readTime/6);
    bookmark.position.x=(.027+.007*(page%6))*(1-.53*lay);
    bookmark.position.y=.024*arc;bookmark.position.z=.019*arc;
    bookmark.rotation.z=-.44*arc;
    place(book,first,source,destination,.018);
    book.rotation.set(mix(.46,1.00+.18*seated,first),Math.PI+.10*first,mix(-.18,.03,first));
    book.rotation.x=mix(book.rotation.x,2.23,touch);
    book.rotation.x=mix(book.rotation.x,-.14,reveal);
    book.rotation.y=mix(book.rotation.y,2*Math.PI-.08,reveal);
    if(stowing)book.rotation.y=mix(book.rotation.y,1.5*Math.PI,1-ramp(t,.56,1.26));
    const unfold=ramp(t,.76,1.35);
    leaves.forEach((leaf,i)=>{leaf.rotation.y=(i===0?1:-1)*mix(1.33,.23,unfold);});
    grip(frame.left,book,-.014,-.044,-.004,ramp(t,.02,.43),[.48,.21,.85],[-.30,.95,-.10],.20);
    frame.left.facing.lerp(temp.set(-.44,.06,.89),first).normalize();
    frame.left.curl=mix(.14,.37,ramp(t,.34,.49));
    grip(frame.right,book,mix(.064,.002,reveal),-.035,.006,ramp(t,.70,1.31),[.33,.06,.94],[.14,.86,-.48],.37);
    // Meet the book on this side of the chest instead of chasing its
    // shrinking edge across the body while it is still inside the portal.
    frame.right.wrist.x=Math.min(frame.right.wrist.x,-.054);
    const scanX=.038*Math.sin(readTime*1.75),scanY=.013*Math.sin(readTime*1.05);
    localPoint(book,scanX,.010+scanY,.025,gaze);
    source.copy(portalEntry);
    lens.rotation.set(mix(.55,1.00,second),Math.PI+.10,.045+.055*Math.sin(workingTime*1.3));
    destination.copy(gaze).sub(temp.set(cx,cy,0).applyQuaternion(lens.quaternion));
    destination.add(temp.set(0,0,.065).applyQuaternion(book.quaternion));
    destination.y-=.088*lower;
    destination.x+=.128*lower;
    destination.z+=.056*lower;
    lens.rotation.x=mix(lens.rotation.x,.16,lower);
    place(lens,second*(1-returnLens),source,destination,.025);
    if(returnLens>0)aperture(portalEntry.x,portalEntry.y,portalEntry.z,Math.sin(returnLens*Math.PI));
    grip(lensHand,lens,.002,.001,0,1,[.48,.21,.85],[-.30,.95,-.10],.45);
    lensHand.facing.lerp(temp.set(-.57,.43,.70),second).normalize();
    frame.left.wrist.lerp(lensHand.wrist,handoff);
    frame.left.facing.lerp(lensHand.facing,handoff).normalize();
    frame.left.thumb.lerp(lensHand.thumb,handoff).normalize();
    frame.left.curl=mix(.31,.48,handoff);
    if(reveal>0){
      // The book hand supports the spine. The free index follows the actual
      // compass emblem, including both the book rotation and the leaf hinge.
      localPoint(leaves[1],.042,.014,.026,destination);
      localPoint(book,destination.x,destination.y,destination.z,gaze);
      temp.set(-.85,-.26,-.46).normalize();
      frame.left.wrist.lerp(gaze,reveal);
      frame.left.indexPad=reveal;
      frame.left.facing.lerp(temp,reveal).normalize();
      frame.left.thumb.lerp(temp.set(-.24,.96,-.12),reveal).normalize();
      frame.left.pad*=1-reveal;
      frame.left.curl=mix(frame.left.curl,.91,reveal);
      frame.left.point=reveal;
    }
    frame.look.copy(portal.position).lerp(gaze,second);
    frame.look.lerp(lens.position,lower);
    const glance=readTime%13;
    frame.look.lerp(temp.set(.05,.20,.38),ramp(glance,10.8,11.4)*(1-ramp(glance,12.0,12.8))*second*(1-lower));
    frame.look.lerp(temp.set(.015,.20,.45),.88*reveal);
    if(touch>0){
      localPoint(bookmark,0,-.053,.019,destination);
      localPoint(leaves[1],destination.x,destination.y,destination.z,gaze);
      localPoint(book,gaze.x,gaze.y,gaze.z,destination);
      frame.left.wrist.lerp(destination,touch);
      frame.left.facing.lerp(temp.set(-.86,-.38,-.34),touch).normalize();
      frame.left.thumb.lerp(temp.set(-.24,.93,-.21),touch).normalize();
      frame.left.indexPad=touch;frame.left.point=touch*.94;
      frame.left.pad*=1-touch;
      frame.left.curl=mix(frame.left.curl,.65,touch);
      frame.look.lerp(destination,touch);
    }
  }
  function coding(t,seated,finish){
    const age=finish?.age||0;
    const fist=finish?.value==='success'?(finish.weight??1)*ramp(age,.04,.47)*(1-ramp(age,.99,1.50)):0;
    const reveal=ramp(t,.28,.85),type=ramp(t,.52,1.32);
    frame.screen=ramp(t,1.62,2.05);
    keyMaterial.uniforms.reveal.value=reveal;
    board.visible=reveal>.001;
    board.position.set(0,-.092-.067*seated-.009*(1-reveal),.163+.068*seated);
    board.scale.setScalar(.78+.22*reveal);
    board.scale.y*=reveal;
    // Local +Z is the key surface. Tilt it up and back toward the
    // typist (-Z in character space); the nearer spacebar is the low edge.
    board.rotation.set(-2.16,0,0);
    frame.weight=ramp(t,0,.70);
    // Both knees are animated, including the raised knee of the crossed leg.
    // Place the lowest chassis corner above the knee and the fabric covering it.
    let kneeY=-Infinity;
    for(const knee of [bones.leftLowerLeg,bones.rightLowerLeg]){
      kneeY=Math.max(kneeY,vrm.scene.worldToLocal(knee.getWorldPosition(temp)).y);
    }
    let bottom=0;
    for(const x of [-.108,.108])for(const y of [-.05,.05]){
      bottom=Math.min(bottom,temp.set(x,y,.0112).multiply(board.scale).applyQuaternion(board.quaternion).y);
    }
    board.position.y=Math.max(board.position.y,(kneeY-anchor.y)/(height*scale)+.019-bottom);
    for(const [index,s] of [-1,1].entries()){
      const h=s>0?frame.left:frame.right;
      const reach=ramp(t,.21+index*.12,1.05+index*.12);
      grip(h,board,s*.105,.005,.023,reach,[s*.48,.18,.86],[-s*.30,.95,-.10],.28);
      h.facing.lerp(temp.set(-s*.25,-.28,.93),reveal).normalize();
      if(s<0)h.wrist.x=Math.min(h.wrist.x,-.056);
      const typingTime=Math.max(0,t-.86)+workingTime;
      const phase=typingTime*(index?2.89:3.13)+index*.51+.10*Math.sin(typingTime*1.6+index);
      const stroke=phase%1,key=Math.floor(phase),travel=ramp(stroke,0,.35);
      const cols=[0,2,1,3,2,0],rows=[1,0,1,2,0];
      const prev=Math.max(0,key-1);
      const bank=s<0?1:7,col=bank+cols[key%6],row=rows[key%5];
      const x=mix(keyX(bank+cols[prev%6]),keyX(col),travel);
      const y=mix(keyY(rows[prev%5]),keyY(rows[key%5]),travel);
      const hit=Math.sin(stroke*Math.PI)**4*(1-typingPause);
      const pressure=type*ramp(stroke,.29,.49)*(1-ramp(stroke,.53,.80))*(s>0?1-fist:1)*(1-typingPause);
      pressKey(side>0?index:1-index,row*12+col,pressure);
      localPoint(board,x,y,.032+.010*(1-hit)-keyTravel*pressure,press);
      press.x+=s*.014;press.z-=.043;
      h.wrist.lerp(press,type);
      h.wrist.add(temp.set(0,0,.033*Math.sin(Math.PI*type)).applyQuaternion(board.quaternion));
      h.pad=1-type;
      h.facing.lerp(temp.set(-s*.16,.07,.98),type).normalize();
      h.thumb.lerp(temp.set(-s*.98,.05,-.10),type).normalize();
      h.curl=mix(.35,.15,type);h.tap=hit*type;
      // Index-pad IK meets the moving face at the bottom of each stroke.
      if(type>.001){
        localPoint(board,x,y,restZ+.0025+.014*(1-hit)-keyTravel*pressure,temp);
        const contact=type*(s>0?1-fist:1);
        h.wrist.lerp(temp,contact);
        h.indexPad=contact;
      }
      if(s>0 && fist>0){
        h.wrist.lerp(temp.set(.135,.108,.125),fist);
        h.facing.lerp(temp.set(.12,.67,.73),fist).normalize();
        h.thumb.lerp(temp.set(-.90,.32,-.15),fist).normalize();
        h.fist=fist;h.curl=mix(h.curl,1.32,fist);h.tap*=1-fist;
      }
    }
    updateKeys();
    frame.look.copy(board.position).lerp(temp.set(.015,.19,.47),fist);
  }
  function painting(t){
    const snap=ramp(t,.09,.38),release=ramp(t,.39,.49),show=ramp(t,.43,.81);
    const stowing=usedPortal && !matchesRequest();
    const fetch=ramp(t,.70,1.20),pull=stowing?ramp(t,.86,1.48):ramp(t,1.28,2.18);
    canvas.visible=show>.001;canvas.scale.setScalar(show);
    canvas.position.set(-.106,.049,.153);
    canvas.rotation.set(-.77,.67,.045);
    aperture(portalEntry.x,portalEntry.y,portalEntry.z,ramp(t,.75,1.06)*(1-ramp(t,1.86,2.15)));
    flash.visible=requested==='paint' && t>.39 && t<.69;
    flash.position.set(.111,.077,.135);
    flash.scale.setScalar(ramp(t,.39,.46)*(1-ramp(t,.47,.69)));
    // Reveal the illustration along the exact path followed by the bristles.
    const cycle=4*1.40, stage=workingTime%(cycle+1.6);
    const assess=ramp(stage,cycle,cycle+.40)*(1-ramp(stage,cycle+1.05,cycle+1.6));
    const clockStroke=(Math.floor(workingTime/(cycle+1.6))*cycle+Math.min(stage,cycle))/1.40,index=Math.floor(clockStroke)%paths.length;
    const pass=Math.floor(clockStroke/paths.length);
    const progress=Math.min(1,(clockStroke%1)/.85),points=paths[index];
    const part=progress*(points.length-1),j=Math.min(points.length-2,Math.floor(part));
    const lift=ramp(clockStroke%1,.85,1),next=paths[(index+1)%paths.length][0];
    const x=mix(mix(points[j][0],points[j+1][0],part-j),next[0],lift);
    const y=mix(mix(points[j][1],points[j+1][1],part-j),next[1],lift);
    for(const [i,{dry,fresh}] of paintLines.entries()){
      // Repaint over the previous layer. A long request keeps producing
      // visible strokes without replaying the entrance or clearing the canvas.
      dry.visible=pass>0;
      if(dry.visible)dry.material.color.setHex(palettes[(pass-1)%palettes.length][i]);
      fresh.material.color.setHex(palettes[pass%palettes.length][i]);
      const amount=i<index?paths[i].length-1:i===index?Math.floor(part):0;
      fresh.geometry.setDrawRange(0,amount*6);
    }
    localPoint(canvas,x,y,.007,gaze);
    brush.rotation.set(-.50,-.64,-.10+.09*Math.sin(workingTime*2.7));
    brush.quaternion.premultiply(canvas.quaternion);
    destination.copy(gaze).sub(temp.set(-.028,.034,.002).applyQuaternion(brush.quaternion));
    destination.add(temp.set(0,0,.016*Math.sin(Math.PI*lift)).applyQuaternion(canvas.quaternion));
    destination.add(temp.set(.087,.063,.062).multiplyScalar(assess));
    const spin=ramp(stage,cycle+.24,cycle+1.30);
    if(spin>0 && spin<1){
      // Rotate the shaft about the pinch, so it turns in her fingers.
      brushPivot.set(.022,-.027,0).applyQuaternion(brush.quaternion);
      brush.rotateZ(tau*spin);
      destination.add(brushPivot).sub(temp.set(.022,-.027,0).applyQuaternion(brush.quaternion));
    }
    const wipe=stowing?ramp(2.28-t,0,.39):0;
    if(wipe>0){
      const stroke=ramp(2.28-t,.39,.78);
      localPoint(canvas,wipeCloth.position.x+mix(-.016,.014,stroke),
                 wipeCloth.position.y+mix(.010,-.007,stroke),wipeCloth.position.z+.005,gaze);
      // The tip itself traverses the linen. The holding wrist follows the shaft.
      source.copy(gaze).sub(temp.set(-.028,.034,.002).applyQuaternion(brush.quaternion));
      destination.lerp(source,wipe);
    }
    place(brush,pull,portalEntry,destination,.025);
    grip(frame.left,brush,.022,-.027,0,ramp(t,0,.30),[-.44,.45,.77],[-.32,.90,-.3],.48);
    source.set(.106+.013*release,.048+.024*snap-.012*release,.124);
    frame.left.wrist.lerpVectors(source,frame.left.wrist,fetch);
    frame.left.curl=mix(.22+.39*snap-.45*release,.48,fetch);
    frame.left.snap=(1-fetch)*snap*(1-release);
    grip(frame.right,canvas,-.059,-.075,-.010,show,[.16,.83,.37],[.83,.12,-.36],.38);
    frame.look.copy(portalEntry).lerp(gaze,pull).lerp(brush.position,assess*(1-wipe));
  }
  function inspectPhoto(t){
    const raise=ramp(t,0,.94),study=workingTime;
    photo.visible=raise>.001;photo.scale.setScalar(ramp(t,0,.34));
    photo.position.set(.058,mix(-.045,.049,raise)+.004*Math.sin(study*1.35),.145);
    photo.rotation.set(-1.05+.12*Math.sin(study*1.42),-.40+.17*Math.sin(study*.97),-.09+.06*Math.sin(study*1.22));
    grip(frame.left,photo,.061,-.046,-.004,raise,[-.20,.69,.66],[-.83,.22,-.30],.45);
    grip(frame.right,photo,-.058+.008*Math.sin(study),-.043,.008,raise,[.51,.64,.48],[.10,.51,-.85],.48);
    frame.right.point=.85;
    localPoint(photo,.029*Math.sin(study*1.18),.018*Math.cos(study),.005,frame.look);
  }
  const intentOffset=vec(),intentFacing=vec(),intentThumb=vec();
  const headPose=new T.Quaternion(),rootPose=new T.Quaternion();
  function followHead(current){
    if(current?.kind!=='think')return;
    const hand=current[current.thoughtSide];
    hand.wrist.copy(intentOffset);hand.wrist.x*=side;
    vrm.scene.worldToLocal(bones.head.localToWorld(hand.wrist));
    bones.head.getWorldQuaternion(headPose);
    vrm.scene.getWorldQuaternion(rootPose).invert();
    headPose.premultiply(rootPose);
    hand.facing.copy(intentFacing);hand.facing.x*=side;hand.facing.applyQuaternion(headPose);
    hand.thumb.copy(intentThumb);hand.thumb.x*=side;hand.thumb.applyQuaternion(headPose);
  }
  function thinking(t){
    const lift=ramp(t,0,duration.think);
    vrm.scene.worldToLocal(bones.head.getWorldPosition(destination));
    destination.sub(anchor).multiplyScalar(1/height);
    const hand=frame.right;
    const point=ramp(ideaTime,.06,.52);
    hand.weight=lift;hand.pad=1;hand.curl=.59;hand.point=.96;
    intentOffset.set(-.040-.095*point*scale,-.051+.095*point*scale,.075+.015*point*scale).multiplyScalar(height);
    intentFacing.set(.29-.28*point,.92,-.25+.29*point).normalize();
    intentThumb.set(.80,-.26,-.37).normalize();
    frame.left.weight=0;
    const glance=Math.sin(workingTime*.68)*.045*(1-point);
    frame.look.copy(destination).add(temp.set(-.17*(1-point)+glance,.115*(1-point)+.012*Math.sin(workingTime*.93),.27));
    frame.surprise=ramp(ideaTime,.08,.32)*(1-ramp(ideaTime,.67,1.03));
    const age=t+workingTime;
    for(let i=0;i<3;i++){
      frame.marks[i]=ramp(age,.26+i*.29,.52+i*.29)*(1-ramp(ideaTime,0,.24))*lift;
    }
    frame.marks[3]=ramp(ideaTime,.11,.39)*(1-ramp(ideaTime,.96,1.32));
  }
  function computer(){
    // Each hand gets a reach, a readable hold and a full return before the next cue.
    const halfCycle=5.8;
    const phase=workingTime%(2*halfCycle);
    const leftTurn=phase<halfCycle;
    const t=phase%halfCycle;
    const reach=ramp(t,.40,1.65)*(1-ramp(t,3.90,5.12));
    // Alternate a quiet held point with a small outward trace. Then lower
    // the hand completely before nodding back toward the center.
    const trace=Math.floor(workingTime/halfCycle)%4>=2
      ? ramp(t,2.10,2.86)*(1-ramp(t,3.10,3.78)) : 0;
    const nod=ramp(t,5.13,5.40)*(1-ramp(t,5.40,5.78));
    for(const s of [-1,1]){
      const h=s>0?frame.left:frame.right;
      const extension=(s>0)===leftTurn?reach:0;
      // At zero influence the ordinary standing rig supplies the entire arm.
      h.weight=extension;
      h.pad=0;
      h.wrist.set(s*(.185+.022*trace),.132+.009*trace,.102);
      h.facing.set(s*.06,.987,.15).normalize();
      h.thumb.set(-s*.89,.13,.16).normalize();
      h.curl=.83;
      h.point=1;
    }
    const head=vrm.scene.worldToLocal(bones.head.getWorldPosition(temp));
    const pointing=leftTurn?frame.left:frame.right;
    const eyeLevel=(head.y-anchor.y)/(height*scale);
    frame.look.set(pointing.wrist.x*reach,mix(eyeLevel,pointing.wrist.y+.035,reach)-.04*nod,.44);
  }
  function matchesRequest(){
    return active===requested && side===(requested==='computer'?1:requestedSide) &&
      scale===(requestedCompact?.79:1) && (active!=='research' || context===requestedContext);
  }
  function clear(){
    brushSlip?.reset();
    savePage();
    if(root.parent)root.removeFromParent();
    anchored=false;active=null;time=0;workingTime=0;ideaTime=0;heldFinish=null;releaseTime=0;typingGlance=0;typingPause=0;usedPortal=false;sparkTime=0;
  }
  return {
    paintShelf(value){brushSlip?.setShelf(value);},
    set(kind,chat='preview',portalSide=1,compact=false){
      requestedCompact=compact===true;
      requested=Object.hasOwn(duration,kind)?kind:null;
      requestedContext=chat||'preview';requestedSide=portalSide<0?-1:1;
    },
    followHead,terminalText,
    dispose(){
      clear();requested=null;readingPositions.clear();
      for(const texture of terminalTextures)texture.dispose();
      const buffers=new Set(),materials=new Set();
      root.traverse(n=>{
        if(n.geometry)buffers.add(n.geometry);
        if(n.material)materials.add(n.material);
      });
      for(const g of buffers)g.dispose();
      for(const m of materials)m.dispose();
    },
    update(dt,available,target,seated=0,finish=null,thoughtAge=0,moving=false,task=null,handsBusy=false,attention=0){
      if(!available){
        // A hidden workspace keeps its timeline. Ordinary travel never
        // enters this branch, even when both hands are supporting the body.
        if(active && matchesRequest()){
          root.visible=false;anchored=false;
        }else clear();
        return null;
      }
      root.visible=true;
      dt=Math.max(0,dt);clock+=dt;
      if(sparkTime>0 && requested)clear();
      if(active && !matchesRequest()){
        // An interrupt can land anywhere in the reveal. Return from the
        // sampled pose before rewinding the prop extraction animation.
        if(heldFinish && releaseTime>0){
          const spent=Math.min(dt,releaseTime);
          releaseTime-=spent;dt-=spent;
        }
        // The realization bridges a completed thought and the next activity.
        if(active==='think' && active!==requested && (ideaTime>0 || time>=.45)){
          const hold=Math.min(dt,Math.max(0,1.12-ideaTime));
          ideaTime+=dt;dt-=hold;
        }
        // A stop can arrive with the index overhead. Give the arm the same
        // time to settle as a return in the pointing loop (about 0.85 s).
        const stowRate=active==='computer'?.55:active==='code'?2.4:active==='think'?1.20:1.35;
        const spent=Math.min(dt,time/stowRate);time-=spent*stowRate;
        if(time<=.00001){
          dt-=spent;
          if(!requested && usedPortal){
            sparkTime+=dt;
            if(sparkTime>=.70)clear();
          }else clear();
        }
      }
      if(!active && requested){
        active=requested;context=requestedContext;
        readTime=readingPositions.get(context)||0;
        side=active==='computer'?1:requestedSide;
        scale=requestedCompact?.79:1;
        root.scale.set(side*height*scale,height*scale,height*scale);
        vrm.scene.add(root);
      }
      if(!active)return null;
      const end=duration[active];
      const currentRequest=matchesRequest();
      if(currentRequest){time=Math.min(end,time+dt);ideaTime=0;}
      frame.kind=active;frame.operating=time>=end-.00001 && currentRequest && !brushSlip?.busy;
      frame.scanX=0;
      const observing=active==='code' && frame.operating && !finish && task && task.kind!=='type';
      const readAge=observing?task.age%5.6:0;
      const reading=observing?ramp(readAge,.12,.55)*(1-ramp(readAge,task.kind==='run'?1.4:2.2,2.75)):0;
      if(active==='code'){
        // Release the keys for one thinking beat, then resume at the same stroke.
        const pause=frame.operating && !finish?ramp(thoughtAge,0,.26)*(1-ramp(thoughtAge,.93,1.42)):0;
        typingPause+=(Math.max(pause,reading,Number(handsBusy),attention)-typingPause)*(1-Math.exp(-16*dt));
      }
      if(frame.operating){
        workingTime+=active==='code'?dt*(1-typingPause):dt;
        if(!screenActivities && (active==='research' || active==='paint'))usedPortal=true;
      }
      frame.weight=ramp(time,0,active==='computer'?.47:.19);
      book.visible=lens.visible=board.visible=readout.visible=departingSpark.visible=portal.visible=canvas.visible=brush.visible=flash.visible=photo.visible=false;
      frame.left=leftHand;frame.right=rightHand;
      frame.marks.fill(0);frame.surprise=0;frame.brushAttention=0;frame.screen=0;
      if(currentRequest && active!=='think' && thoughtAge>0){
        for(let i=0;i<3;i++)frame.marks[i]=ramp(thoughtAge,i*.23,.24+i*.23);
      }
      frame.left.snap=frame.right.snap=0;
      frame.left.indexPad=frame.right.indexPad=frame.left.fist=frame.right.fist=0;
      frame.left.point=frame.right.point=frame.left.tap=frame.right.tap=0;
      vrm.scene.worldToLocal((bones.chest||bones.spine).getWorldPosition(anchor));
      if(active==='code' && !moving && time>=1){
        if(!anchored){deskAnchor.copy(anchor);anchored=true;}
        anchor.copy(deskAnchor);
      }else anchored=false;
      root.position.copy(anchor);
      if(frame.operating){
        heldFinish=finish;releaseTime=finish && finish.age<2.1 ? .38 : 0;
      }else{
        finish=heldFinish && releaseTime>0
          ? {value:heldFinish.value,age:heldFinish.age,weight:ramp(releaseTime,0,.38)} : null;
      }
      if(screenActivities && ['research','paint','inspect_image'].includes(active)){
        frame.left.weight=frame.right.weight=0;
        frame.look.set(0,.062-.067*seated,.278+.068*seated);
      }
      else if(active==='research'){
        if(frame.operating && (!finish || finish.age>2.15))readTime+=dt;
        research(time,seated,finish);
      }
      else if(active==='code'){
        coding(time,seated,finish);
        readout.visible=frame.screen>.001;
        if(readout.visible){
          readout.position.copy(board.position);
          // The screen unfolds from just above the far row of keys.
          readout.position.y+=.052+.083*frame.screen;
          readout.position.z+=.115;
          readout.scale.set(side*1.07,frame.screen*(.166/.153),1);
          readout.material.opacity=frame.screen;
        }
      }
      else if(active==='paint'){
        painting(time);
        brushSlip?.update(dt,time,side,currentRequest,frame);
      }
      else if(active==='inspect_image')inspectPhoto(time);
      else if(active==='think')thinking(time);
      else computer();
      // A standalone task uses the same frame and arc as the coding desk.
      // Its center surface is an anchor for the external display only.
      if(active!=='code'){
        readout.position.set(0,.062-.067*seated,.278+.068*seated);
        readout.scale.set(side*1.07,.166/.153,1);
      }
      // Runa's forward is +Z. The reader's right is -X in character space.
      // Set pitch from the reader's eyes in the prop frame, independent of camera or travel yaw.
      if(bones.leftEye && bones.rightEye){
        bones.leftEye.getWorldPosition(gaze);
        gaze.lerp(bones.rightEye.getWorldPosition(temp),.5);
      }else bones.head.getWorldPosition(gaze);
      root.worldToLocal(gaze);
      const pitch=Math.atan2(gaze.y-readout.position.y,readout.position.z-gaze.z);
      readout.rotation.set(-pitch,Math.PI,0,'YXZ');
      rear.material.opacity=readout.material.opacity;
      frame.workstation=readout;
      if(active==='code' && frame.screen<1){
        // Side cards keep their full size while the central terminal unfolds.
        cardAnchor.position.set(0,.062-.067*seated,.278+.068*seated);
        if(readout.visible)cardAnchor.position.lerp(readout.position,frame.screen);
        cardAnchor.scale.set(side*1.07,.166/.153,1);
        const cardPitch=Math.atan2(gaze.y-cardAnchor.position.y,cardAnchor.position.z-gaze.z);
        cardAnchor.rotation.set(-cardPitch,Math.PI,0,'YXZ');
        frame.workstation=cardAnchor;
      }
      frame.followingSpark=sparkTime>0;
      if(frame.followingSpark){
        const flight=sparkTime/.70;
        departingSpark.visible=true;
        departingSpark.position.copy(portalEntry);
        departingSpark.position.x+=.037*Math.sin(Math.PI*flight)-.065*flight;
        departingSpark.position.y+=.205*flight+.027*Math.sin(flight*Math.PI);
        departingSpark.position.z+=.042*flight;
        departingSpark.rotation.z=flight*2.7;
        departingSpark.scale.setScalar(ramp(flight,0,.15)*(1-ramp(flight,.65,1)));
        frame.left.weight=frame.right.weight=0;
        frame.look.copy(departingSpark.position);
        frame.weight=1-ramp(flight,.62,1);
      }
      frame.keyboard=board.visible?board:null;
      frame.terminal=readout.visible?readout:null;
      for(const h of [frame.left,frame.right]){
        h.wrist.x*=side;h.facing.x*=side;h.thumb.x*=side;
        h.wrist.multiplyScalar(height*scale).add(anchor);
      }
      if(side<0){frame.left=rightHand;frame.right=leftHand;}
      frame.look.x*=side;
      frame.look.multiplyScalar(height*(active==='think'?1:scale)).add(anchor);
      frame.typingGlance=0;
      if(active==='code'){
        const beat=workingTime%15;
        const glance=frame.operating && !finish?Math.max(reading,.63*typingPause,ramp(beat,8,8.48)*(1-ramp(beat,9.12,9.82))):0;
        if(reading && task.kind==='scan')frame.scanX=-.086*reading*Math.cos((readAge-.45)*2.8);
        typingGlance+=(glance-typingGlance)*(1-Math.exp(-12*dt));
        frame.typingGlance=typingGlance;
        if(typingGlance>.001){
          // Raise the gaze to the first line of the actual terminal.
          vrm.scene.worldToLocal(readout.localToWorld(temp.set(0,.026,0)));
          frame.look.lerp(temp,typingGlance);
        }
      }
      frame.thoughtSide=side>0?'right':'left';
      followHead(frame);
      return frame;
    }
  };
}
