"""Recognize laughs in the mono 16 kHz Codex playback tap."""
from pathlib import Path
import sys
import time

RUNTIME = Path.home()/".local/share/runa-codex/laugh-runtime"
MODEL = Path(__file__).with_name("assets")/"yamnet.tflite"


class LaughDetector:
    def __init__(self):
        if RUNTIME.is_dir() and str(RUNTIME) not in sys.path:
            sys.path.append(str(RUNTIME))
        import numpy
        from ai_edge_litert.interpreter import Interpreter
        self.np=numpy
        self.net=Interpreter(model_path=str(MODEL),num_threads=1)
        self.net.allocate_tensors()
        inp=self.net.get_input_details()[0]
        self.size=int(inp["shape"][0])
        self.input=inp["index"]
        self.output=self.net.get_output_details()[0]["index"]
        self.buffer=bytearray()
        self.streak=0
        self.last=0

    def detect(self,pcm):
        self.buffer.extend(pcm)
        if len(self.buffer)<self.size*2:
            return False
        frame=self.np.frombuffer(self.buffer[:self.size*2],dtype="<i2").astype("float32")/32768
        del self.buffer[:6400]  # 200 ms hop
        if abs(frame).max()<.004:
            self.streak=0
            return False
        self.net.set_tensor(self.input,frame)
        self.net.invoke()
        # AudioSet Laughter through Chuckle, chortle (inclusive).
        score=self.net.get_tensor(self.output)[0,13:19].max()
        self.streak=self.streak+1 if score>=.135 else 0
        now=time.monotonic()
        if (score>=.38 or self.streak==2) and now-self.last>2.2:
            self.last=now
            return True
        return False
