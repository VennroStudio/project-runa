"""Measure the audio level of Codex playback streams."""
import array
import json
import math
import os
from pathlib import Path
import select
import subprocess
import threading
from laughter import LaughDetector
from rounded_vowel import RoundedVowel
import time

ROOT = Path(__file__).resolve().parent
def pulse_list(kind):
    result = subprocess.run([ROOT/"bin/pactl","-f","json","list",kind], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL,timeout=2,check=True)
    return json.loads(result.stdout)


def codex_stream(stream):
    props = stream.get("properties",{})
    pid = str(props.get("application.process.id",""))
    if not pid.isdecimal(): return False
    try: exe = Path(f"/proc/{pid}/exe").resolve(strict=True)
    except OSError: return False
    return exe.name.lower() in {"chatgpt","codex"} and str(exe).startswith("/usr/lib/chatgpt/")


def meter(index, monitor, cancelled, on_level, on_laugh):
    try:
        detector=LaughDetector()
    except (ImportError,OSError,ValueError,RuntimeError) as error:
        print("Laughter audio detector unavailable:",error,flush=True)
        detector=None
    try:
        vowel=RoundedVowel()
    except (ImportError,OSError,ValueError,RuntimeError) as error:
        print("Vowel analysis unavailable:",error,flush=True)
        vowel=None
    # PulseAudio restricts this monitor to a single playback stream.
    cmd = [ROOT/"bin/parec",f"--monitor-stream={index}",f"--device={monitor}",
           "--raw","--format=s16le","--channels=1","--rate=16000","--latency-msec=40"]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as reader:
        try:
            while not cancelled.is_set():
                if not select.select([reader.stdout],[],[],.15)[0]:continue
                data=os.read(reader.stdout.fileno(),1600)
                if len(data)<2:break
                samples=array.array("h",data[:len(data)//2*2])
                rms=math.sqrt(sum(v*v for v in samples)/len(samples))/32768
                rounded=0.
                if vowel is not None:
                    try:
                        rounded=vowel.detect(data)
                    except (ValueError, RuntimeError, ArithmeticError) as error:
                        # Preserve ordinary speech even if optional analysis fails.
                        print("Vowel analysis stopped:",error,flush=True)
                        vowel=None
                on_level(min(1.0, max(0.0, (rms-.003)*6.5)),rounded)
                if detector and detector.detect(data[:len(samples)*2]):
                    on_laugh("audio")
        finally:
            reader.terminate()
            reader.wait()


def follow_audio(stop, send, on_laugh):
    active={}
    levels={}
    lock=threading.Lock()
    def sample(index,level,rounded):
        with lock:
            now=time.monotonic()
            levels[index]=(now,level,rounded)
            value,shape=max(((v,u) for t,v,u in levels.values() if now-t<.15),default=(0,False))
        send("audio",value,shape)
    try:
        while not stop.is_set():
            try:
                streams=[i for i in pulse_list("sink-inputs") if codex_stream(i)]
                sinks={s["index"]:s["monitor_source"] for s in pulse_list("sinks")} if streams else {}
                targets={(i["index"],sinks[i["sink"]]) for i in streams if i["sink"] in sinks}
                for key in list(active):
                    cancel,worker=active[key]
                    if key not in targets or not worker.is_alive():
                        cancel.set();worker.join(1);del active[key]
                        with lock: levels.pop(key,None)
                for key in targets-active.keys():
                    cancel=threading.Event()
                    worker=threading.Thread(target=meter,args=(*key,cancel,lambda v,u,k=key:sample(k,v,u),on_laugh),daemon=True)
                    active[key]=(cancel,worker);worker.start()
            except (OSError,ValueError,subprocess.SubprocessError):pass
            stop.wait(.65)
    finally:
        for cancel,worker in active.values():
            cancel.set();worker.join(1)
