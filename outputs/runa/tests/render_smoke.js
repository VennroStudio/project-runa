'use strict';

(() => {
  const events=[];
  let renderer,frame,frames=0;
  let expectedRenderError=false;
  let now=performance.now();
  function check(condition,message){
    if(!condition)throw Error(message);
  }
  function report(result){
    return fetch('/render-smoke',{method:'POST',body:JSON.stringify(result)});
  }
  window.addEventListener('error',event=>report({error:event.error?.stack||event.message}));
  // Step the production frame callback with a deterministic clock. Keep
  // GLTF loading, model transitions, WebGL drawing and the stage API intact.
  window.requestAnimationFrame=callback=>{frame=callback;};
  Object.defineProperty(window.performance,'now',{value:()=>now});
  const load=loadAvatar3D;
  loadAvatar3D=async (...args)=>{
    const avatar=await load(...args);
    renderer=avatar;
    return avatar;
  };
  window.webkit={messageHandlers:{runa:{postMessage(message){
    const event=JSON.parse(message);
    events.push(event);
    if(event.kind==='ready')queueMicrotask(run);
    if(event.kind==='error' || (event.kind==='rendererError' && !expectedRenderError)){
      report({error:event.data});
    }
  }}}};

  function step(){
    now+=1000/30;
    check(typeof frame==='function','The stage stopped requesting frames.');
    const callback=frame;
    frame=null;
    callback(now);
    frames++;
    const motion=renderer.captureMotion();
    check(Object.values(motion.joints).every(q=>q.every(Number.isFinite)),
      'The model contains a non-finite joint rotation.');
    return motion;
  }
  function rotationDistance(a,b){
    return 2*Math.acos(Math.min(1,Math.abs(a.reduce((sum,value,i)=>sum+value*b[i],0))));
  }
  async function run(){
    try{
      const api=window.runa;
      const modes=['still','annoyed','walk','jump','catch_edge','peek_hold','vault','arrive','settle',
        'sit','sit_annoyed','recline','rise','dismount','warp_out','warp_in','peek','peek_up','peek_down',
        'cinema','dance','dance_swing','still'];
      const airborne=new Set(['jump','catch_edge','vault','dismount']);
      for(const direction of [1,-1]){
        for(const mode of modes){
          api.travel(mode,direction);
          let initial,max=0;
          for(let index=0;index<18;index++){
            if(mode==='walk')api.walkDistance(.032,1);
            if(airborne.has(mode))api.jumpFrame(Math.min(index/3,1),
              Math.max(0,Math.min((index-3)/12,1)),Math.max(0,(index-15)/3));
            const pose=step().joints.leftLowerLeg;
            initial??=pose;
            max=Math.max(max,rotationDistance(initial,pose));
          }
          if(mode==='walk' || mode==='jump')check(max>.15,`${mode} did not animate the legs.`);
        }
      }
      api.travel('still',1);
      const canvas=document.getElementById('avatar3d');
      const gl=canvas.getContext('webgl2');
      step();
      const pixels=new Uint8Array(canvas.width*canvas.height*4);
      gl.readPixels(0,0,canvas.width,canvas.height,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
      check(pixels.some((value,i)=>i%4===3 && value>127),'WebGL produced no visible avatar.');

      api.work('code','smoke',1);
      api.workPositioned(true);
      for(let index=0;index<100;index++)step();
      check(events.some(event=>event.kind==='workOperating' && event.data==='code'),'Typing scene did not begin.');
      for(let index=0;index<25;index++){
        api.audio(.4);
        step();
      }
      api.probe();
      const state=events.at(-1).data;
      check(state.speaking && state.mouth>.5 && state.attention>.9,'Speech did not sync the mouth and gaze.');
      check(state.workstation?.center && state.terminal,'Coding screen disappeared during speech.');
      for(let index=0;index<45;index++)step();
      api.probe();
      check(events.at(-1).data.mouth===0 && events.at(-1).data.attention<.05,'Speech did not release its pose.');
      expectedRenderError=true;
      renderer.update=()=>{throw Error('intentional smoke test failure');};
      step();
      const fault=events.at(-1);
      check(fault.kind==='rendererError' && fault.data.includes('intentional smoke test failure') && frame===null,
        'The stage did not report and stop after a rendering exception.');
      await report({frames,modes:modes.length});
    }catch(error){
      await report({error:error.stack||String(error)});
    }
  }
})();
