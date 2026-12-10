'use strict';

const notify = (kind,data) => window.webkit.messageHandlers.runa.postMessage(JSON.stringify({kind,data}));

async function init() {
  let canvas=document.getElementById('avatar3d');
  let avatar=await loadAvatar3D();
  const cardImages=createWorkCardImages((key,card)=>avatar.workCard(key,card));
  let pending=null;
  const badges=document.getElementById('work-layers');
  let thoughtSince=null,searching=false;
  let action='Coding', text='coding', owner=null, revealed=0;
  const taskMotion={kind:'type',age:0};
  let scrollStart=0;
  const caption={line:'>',history:[],retiring:null,scroll:1};
  function workCaption(value,context){
    if(value===action && context===owner)return;
    if(owner!==context){
      caption.history=[];caption.retiring=null;caption.scroll=1;
    }else if(action!=='Coding'){
      caption.retiring=caption.history.length===5?caption.history[0]:null;
      caption.history=[...caption.history.slice(-4),'> '+text];
      scrollStart=performance.now();caption.scroll=caption.retiring?0:1;
    }
    action=value;owner=context;
    taskMotion.kind=/^(Searching|Finding)/.test(value)?'scan':
      /^(Reading|Reviewing)/.test(value)?'read':
      /^(Running|Building|Testing|Installing)/.test(value)?'run':'type';
    taskMotion.age=0;
    const split=value.indexOf(' · ');
    text=split<0?value.toLowerCase():value.slice(0,split).toLowerCase()+' '+value.slice(split+3);
    revealed=0;caption.line='>';
  }
  let lastProjection=null,lastProjectionAt=0;
  function reportWorkstation(projection,now){
    if(!projection){
      if(lastProjection){lastProjection=null;notify('workstationProjection',null);}
      return;
    }
    if(lastProjection && now-lastProjectionAt<32)return;
    const bays=['center','research','image'];
    const opacity=Number(canvas.style.opacity||1);
    const moved=!lastProjection || opacity!==lastProjection.opacity || bays.some(bay=>projection[bay].some(([x,y],i)=>
      Math.abs(x-lastProjection[bay][i][0])>.35 || Math.abs(y-lastProjection[bay][i][1])>.35));
    if(moved){
      lastProjectionAt=now;
      lastProjection=Object.fromEntries(bays.map(bay=>[bay,projection[bay].map(([x,y])=>[x,y])]));
      lastProjection.opacity=opacity;
      notify('workstationProjection',lastProjection);
    }
  }
  function drawLayers(state){
    const box=state.terminal||state.layerAnchor;
    badges.hidden=!(box && !state.speaking && searching);
    if(badges.hidden)return;
    badges.style.opacity=canvas.style.opacity;
    const x=Math.min(innerWidth-badges.offsetWidth,box.x+box.width-badges.offsetWidth);
    badges.style.left=Math.max(0,Math.round(x))+'px';
    badges.style.top=Math.max(0,Math.round(box.y)-badges.offsetHeight-2)+'px';
  }
  const current={travel:['still',1],viewport:0,work:null,aim:[0,0],positioned:false,jump:null};
  // Recording intervals uses a fixed buffer. Sort only on explicit request.
  const intervals=new Float64Array(3600);
  let frameCount=0;
  function frameStats(reset=false){
    const count=Math.min(frameCount,intervals.length);
    const sorted=intervals.slice(0,count).sort();
    const quantile=q=>count?sorted[Math.ceil(q*count)-1]:null;
    const result={count,p50:quantile(.5),p95:quantile(.95),p99:quantile(.99),max:quantile(1),
      over50:sorted.reduce((n,ms)=>n+(ms>50),0),over100:sorted.reduce((n,ms)=>n+(ms>100),0)};
    if(reset)frameCount=0;
    return result;
  }
  let volume=0, gain=1.55, heard=0, targetX=0, targetY=0, previous=performance.now();
  let lastVoice=-Infinity,chatGestures=true,deskAttention=false;
  let cue=null, cueStart=0, outcome=null, outcomeStart=0, propResult=false;
  let roundedAudio=false, heardU=0;
  let uRelease=.79, carryU=0, uSpeechStart=null, releaseLipsAt=Infinity;
  let entry=null;

  function placeAtEdge(offset){
    canvas.style.transform=offset?'translateX('+offset+'%)':'';
  }
  const state={x:0,y:0,mouth:0,blink:0,smile:0,nod:0,laugh:0,chuckle:0};
  function draw(now) {
    const interval=now-previous;
    if(interval>0)intervals[frameCount++ % intervals.length]=interval;
    const dt=Math.max(0,Math.min(.1,interval/1000));
    previous=now;
    const blend=1-Math.exp(-dt*12);
    state.x+=(targetX-state.x)*blend;
    state.y+=(targetY-state.y)*blend;
    const level=Math.min(1,volume*gain)*Math.max(0,1-Math.max(0,now-heard)/150);
    // The playback tap is quiet. Expand audible syllables without amplifying
    // the speakers or extending speech detection into the release envelope.
    if(level>.015)lastVoice=now;
    if(state.replyFace && level>.015)state.replyVoiced=true;
    const target=level>.015?1-Math.exp(-10*(level-.01)):0;
    const rate=target>state.mouth?48:19;
    state.mouth+=(target-state.mouth)*(1-Math.exp(-rate*dt));
    if(state.mouth<.005)state.mouth=0;
    state.speaking=now-lastVoice<380;
    state.articulation=Math.min(1,(now-lastVoice<170?1:Math.max(0,(380-now+lastVoice)/210)));
    state.searching=searching;
    state.thoughtOverlay=thoughtSince===null || state.speaking?0:(now-thoughtSince)/1000;
    state.blink=Math.max(0,1-Math.abs(now%4230-2000)/95);
    // Explicit voice cues drive standard VRM controls directly.
    const age=(now-cueStart)/1000;
    const duration=cue==='ou'?uRelease+.26:cue==='oh'?.89:cue==='amused'?1.42:cue==='surprised'?1.85:2.9;
    const phase=Math.min(1,age/duration);
    const smooth=x=>{x=Math.max(0,Math.min(1,x));return x*x*(3-2*x);};
    const strength=cue==='ou'?smooth(age/.065)*(1-smooth((age-uRelease)/.26))
      :cue==='oh'?smooth(age/.09)*(1-smooth((age-.58)/.31))
      :cue?smooth(age/(carryU?.46:cue==='surprised'?.17:.38))*(1-smooth((age-duration+.85)/.85)):0;
    state.carryU=carryU*(1-smooth(age/.46));
    // Keep the gaze and shoulders on the slower cue clock. The lips have
    // their own release so the first word can start before the face settles.
    if(uSpeechStart!==null && now-uSpeechStart>=180 && now-lastVoice>=55)
      releaseLipsAt=Math.min(releaseLipsAt,now-55);
    const heldU=cue==='ou'?strength:state.carryU;
    // Playback rounds just the lips, even on an undirected reply. Keep the
    // authored O and the initial U in charge. Expire stale audio on stream loss.
    const round=now-heard<95 && level>.015 ? Number(roundedAudio) : 0;
    heardU+=(round-heardU)*(1-Math.exp(-dt*(round>heardU?48:37)));
    if(heardU<.01)heardU=0;
    const spokenU=chatGestures && !state.replyFace && !(cue==='oh' && strength>0) ? heardU : 0;
    state.ouWeight=Math.max(heldU*(1-smooth((now-releaseLipsAt)/110)),spokenU);
    // Sustain eye contact through word breaks, then release the desk gently.
    const glance=1-smooth((now-lastVoice-650)/600);
    const reaction=cue && cue!=='hair' && cue!=='glance'
      ? smooth(age/.20)*(1-smooth((age-duration+.35)/.65)):0;
    const desired=chatGestures?Math.max(glance,reaction):0;
    state.attention=(state.attention||0)+(desired-(state.attention||0))*(1-Math.exp(-13*dt));
    const resultPhase=Math.min(1,(now-outcomeStart)/1450);
    const resultWeight=outcome?Math.sin(Math.PI*resultPhase)**2:0;
    state.nod=(cue==='agree' ? strength*(.10+.17*(1-Math.cos(phase*Math.PI*4))*.5) : 0)
      +resultWeight*(outcome==='success'?.13:outcome==='failure'?.095:.035);
    state.resultShake=outcome==='failure'?.10*resultWeight*Math.sin(resultPhase*Math.PI*3):0;
    // Two short voiced pulses. The smile lingers without another shoulder beat.
    const laughPhase=Math.min(1,age/.80);
    state.laugh=cue==='amused'?smooth(age/.12)*(1-smooth((age-.52)/.28)):0;
    state.chuckle=state.laugh*Math.sin(Math.PI*2*laughPhase)**2*(1-.32*laughPhase);
    const grin=cue==='amused'?.62*smooth(age/.16)*(1-smooth((age-.60)/.82)):0;
    state.smile=state.replyFace?0:Math.max(cue==='pleased'?strength*.79:state.laugh*.86,grin,outcome==='success'?.22*resultWeight:0);
    state.workFinish=propResult && now-outcomeStart<2150
      ? {value:outcome,age:(now-outcomeStart)/1000} : null;
    state.expressionWeight=strength;
    state.wink=cue==='wink_left'||cue==='wink_right'
      ? smooth(age/.14)*(1-smooth((age-.35)/.22)):0;
    state.gesture=cue;
    state.gestureAge=(now-cueStart)/1000;
    if(entry?.walking){
      const before=entry.progress;
      entry.elapsed+=dt;
      const t=Math.min(1,entry.elapsed/1.30);
      entry.progress=t*t*(3-2*t);
      const distance=innerWidth/innerHeight*.9;
      avatar.advance((entry.progress-before)*distance,(1-entry.progress)*distance);
      placeAtEdge(-entry.direction*90*(1-entry.progress));
      if(t===1){const serial=entry.serial;entry=null;notify('entryFinished',serial);}
    }
    if(state.terminal){
      const old=Math.floor(revealed);
      revealed=Math.min(text.length,revealed+dt*36);
      if(Math.floor(revealed)!==old)caption.line='> '+text.slice(0,Math.floor(revealed));
    }
    if(caption.retiring){
      caption.scroll=Math.min(1,Math.max(0,(now-scrollStart)/440));
      if(caption.scroll===1)caption.retiring=null;
    }
    state.terminalCaption=caption;
    if(state.terminal)taskMotion.age+=dt;
    state.taskMotion=taskMotion;
    avatar.update(dt,state);
    if(Boolean(state.deskAttention)!==deskAttention){
      deskAttention=Boolean(state.deskAttention);
      notify('deskAttention',deskAttention);
    }
    reportWorkstation(state.workstation,now);
    drawLayers(state);
    requestAnimationFrame(draw);
  }
  function syncCandidate(candidate){
    cardImages.sync(candidate);
    candidate.paintShelf(current.paintShelf);
    if(current.viewport)candidate.viewport(current.viewport,current.viewportWidth);
    if(current.perchRow!=null)candidate.perchRow(current.perchRow);
    candidate.set(...current.travel);
    if(current.clip)candidate.danceClip(current.clip,0);
    if(current.travel[0]==='cinema')candidate.cinemaFacing(current.cinemaFacing??current.travel[1]);
    if(current.jump)candidate.jumpFrame(...current.jump);
    if(current.work)candidate.work(...current.work);
    candidate.workAim(...current.aim);
    candidate.workPositioned(current.positioned);
    if(state.pointerPlay)candidate.cursorPlay?.(state.pointerPlay.x,state.pointerPlay.y,state.pointerPlay.strength,state.pointerPlay.side);
    if(avatar.captureMotion && candidate.restoreMotion)candidate.restoreMotion(avatar.captureMotion());
    candidate.update(0,state);
  }
  async function prepareModel(serial,url){
    if(pending)return;
    const next={serial,canvas:document.createElement('canvas'),avatar:null,bounds:null,events:null,active:false};
    pending=next;
    try{
      next.avatar=await loadAvatar3D(url,next.canvas,(kind,data)=>{
        if(next.active)notify(kind,data);
        else if(kind==='avatarBounds')next.bounds=data;
        else if(next.events)next.events.push([kind,data]);
      });
      if(pending!==next){next.avatar.dispose();return;}
      syncCandidate(next.avatar);  // Render once before offering the candidate to GTK.
      notify('modelPrepared',{serial});
    }catch(error){
      if(pending!==next)return;
      pending=null;
      next.avatar?.dispose();
      notify('modelFailed',{serial,error:String(error)});
    }
  }
  function discardModel(serial){
    if(pending?.serial!==serial)return;
    const discarded=pending;
    pending=null;
    if(discarded.previous){
      const old=discarded.previous;
      old.canvas.style.cssText=canvas.style.cssText;
      canvas.replaceWith(old.canvas);
      canvas=old.canvas;
      avatar=old.avatar;
      cardImages.sync(avatar);
    }
    discarded.avatar?.dispose();
  }
  function activateModel(serial){
    if(pending?.serial!==serial || !pending.avatar || pending.previous)return;
    const next=pending;
    next.events=[];
    try{
      syncCandidate(next.avatar);
      next.canvas.id=canvas.id;
      next.canvas.style.cssText=canvas.style.cssText;
      canvas.replaceWith(next.canvas);
    }catch(error){
      discardModel(serial);
      notify('modelFailed',{serial,error:String(error)});
      return;
    }
    next.previous={avatar,canvas};
    canvas=next.canvas;
    avatar=next.avatar;
    notify('modelActivated',{serial});
  }
  function commitModel(serial){
    if(pending?.serial!==serial || !pending.previous)return;
    const next=pending;
    pending=null;
    next.active=true;
    if(next.bounds)notify('avatarBounds',next.bounds);
    for(const [kind,data] of next.events)notify(kind,data);
    next.events=null;
    next.previous.avatar.dispose();
    next.previous=null;
  }
  function travel(...args){current.travel=args;avatar.set(...args);}
  window.runa={
    workCard:cardImages.set,
    prepareModel,activateModel,commitModel,discardModel,frameStats,
    playfulOffset(percent){document.body.style.transform=percent ? "translateX("+percent+"%)" : "";},
    prepareEntry(serial,direction){
      entry={serial,direction,walking:false,elapsed:0,progress:0};
      placeAtEdge(-direction*90);
      notify('entryPrepared',serial);
    },
    startEntry(serial,direction){
      if(entry?.serial!==serial)return;
      travel('walk',direction,true);
      entry.walking=true;
    },
    travel,
    danceClip(clip,offset){current.clip=clip;avatar.danceClip(clip,offset);},
    danceFraming(offset){avatar.danceFraming(offset);},
    musicSway(active){state.musicSway=active;},
    cinemaFacing(side){current.cinemaFacing=side;avatar.cinemaFacing(side);},
    waveGoodbye(){avatar.waveGoodbye();},
    work(...args){
      if(propResult){outcome=null;propResult=false;}
      current.work=args[0]?args:null;avatar.work(...args);
    },
    workCaption,
    workLayers(thought,lookup){
      thoughtSince=thought?(thoughtSince??performance.now()):null;
      searching=lookup;
    },
    workFinish(value){
      if(!['found','empty','success'].includes(value))return;
      propResult=true;outcome=value;outcomeStart=performance.now();
    },
    workAim(...args){current.aim=args;avatar.workAim(...args);},
    workPositioned(ready){current.positioned=ready;avatar.workPositioned(ready);},
    viewport(height,width){current.viewport=height;current.viewportWidth=width;avatar.viewport(height,width);},
    perchRow(row){current.perchRow=row;avatar.perchRow(row);},
    paintShelf(shelf){current.paintShelf=shelf;avatar.paintShelf(shelf);},
    seatShift(distance){avatar.seatShift(distance);},
    jumpFrame(...args){current.jump=args;avatar.jumpFrame(...args);},
    walkDistance(...args){avatar.advance(...args);},
    cursorPlay(x,y,strength,side){state.pointerPlay={x,y,strength,side};avatar.cursorPlay?.(x,y,strength,side);},
    highFive(clap=false){avatar.highFive(clap);},
    reconcile(){avatar.reconcile();},
    workResult(value){
      if(['success','failure','cancelled','unknown'].includes(value)){
        propResult=false;outcome=value;
        outcomeStart=performance.now();
      }
    },
    gaze(x,y){targetX=x;targetY=y;},
    audio(level,rounded=false){volume=level;roundedAudio=rounded;heard=performance.now();},
    gain(value){gain=value;},
    chatGestures(enabled){chatGestures=enabled;if(!enabled){cue=null;carryU=0;state.replyFace=null;}},
    replyFace(value){
      state.replyFace=chatGestures?value:null;
      state.replyVoiced=false;
      if(value){cue=null;carryU=0;uSpeechStart=null;releaseLipsAt=Infinity;heardU=0;}
    },
    expression(value,joinAfter){
      if(['agree','pleased','amused','annoyed','sad','surprised','oh','ou','oops','startled','relaxed','wink_left','wink_right','smile','neutral','hair','glance'].includes(value)){
        // Keep U through brief voice gaps. Never start the next beat without
        // its playback cue, and release normally if the reply is interrupted.
        carryU=cue==='ou' && state.gesture==='ou' && (value==='oops'||value==='sad')?state.expressionWeight:0;
        uRelease=value==='ou' && joinAfter>0?Math.min(1.95,joinAfter+.35):.79;
        cue=value;cueStart=performance.now();
        if(!carryU){
          uSpeechStart=value==='ou' && joinAfter>0?cueStart:null;
          releaseLipsAt=uSpeechStart===null?Infinity:cueStart+Math.min(400,joinAfter*1000);
        }else releaseLipsAt=Math.min(releaseLipsAt,cueStart);
      }
    },
    probe(){notify('probe',{...state,cardBays:cardImages.visibleBays(),danceClip:current.clip??null});}
  };
  addEventListener('resize',()=>avatar.resize());
  requestAnimationFrame(draw);
  notify('ready',true);
}

init().catch(error=>{
  const label=document.querySelector('#error');
  label.hidden=false;
  label.textContent=String(error);
  notify('error',String(error));
});
