"""Offline articulation regressions. Synthetic speech spectra, no audio device."""
import array
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rounded_vowel import RoundedVowel


def waveform(harmonics, ms, pitch=250, amplitude=720):
    return array.array("h", (
        round(amplitude*sum(gain*math.sin(2*math.pi*pitch*h*i/16000)
                            for h,gain in harmonics))
        for i in range(16*ms)
    )).tobytes()


U = [(1,1), (2,.26), (3,.12), (4,.03), (6,.003)]
A = [(1,.7), (2,.3), (3,1), (5,.55), (10,.18)]


class Rounding(unittest.TestCase):
    def setUp(self):
        try:
            self.detector=RoundedVowel()
        except ImportError as error:
            self.skipTest(str(error))

    def test_repeated_u_and_immediate_release_on_next_syllable(self):
        for pitch in (250,275,200,175):
            self.assertEqual(self.detector.detect(waveform(U,320,pitch)),1)
            self.assertFalse(self.detector.detect(waveform(A,40,pitch)))
            self.assertFalse(self.detector.detect(bytes(1280)))

    def test_rejects_silence_noise_hum_and_brief_transitions(self):
        for block in [bytes(12800),waveform([(1,1)],400),waveform(A,400),
                      waveform(U,400,amplitude=40)]:
            self.assertFalse(self.detector.detect(block))
            self.detector.detect(bytes(1280))

    def test_a_short_onset_partly_closes_aa_before_full_rounding(self):
        first=self.detector.detect(waveform(U,40))
        self.assertGreater(first,0)
        self.assertLess(first,1)
        self.assertLess(self.detector.detect(waveform(U,40)),1)
        self.assertEqual(self.detector.detect(waveform(U,20)),1)
        self.assertEqual(self.detector.detect(bytes(1280)),0)

    def test_irregular_packets_do_not_change_shape(self):
        raw=waveform(U,360)+bytes(3200)+waveform(U,320)+waveform(A,120)
        for size in (127,320,640,1280,1600):
            trace=[]
            for at in range(0,len(raw),size):
                value=self.detector.detect(raw[at:at+size])==1
                if not trace or value!=trace[-1]:
                    trace.append(value)
            self.assertEqual(trace,[False,True,False,True,False])
