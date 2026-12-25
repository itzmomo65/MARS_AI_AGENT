import unittest
from array import array

from mars.voice.local import SoundDeviceMicrophone


def block(level):
    return array("h", [level, -level] * 800).tobytes()


class FakeStream:
    def __init__(self, levels):
        self.levels, self.reads = list(levels), 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, _frames):
        self.reads += 1
        return block(self.levels.pop(0) if self.levels else 20), False


class PhraseCaptureTests(unittest.TestCase):
    def record(self, levels, **options):
        stream = FakeStream(levels)
        microphone = SoundDeviceMicrophone()
        microphone._backend = lambda: type("Backend", (), {"RawInputStream": lambda *a, **k: stream})()
        microphone._started = True
        audio = microphone.capture_phrase(options.pop("timeout", 10), **options)
        return audio, stream

    def seconds(self, audio):
        return len(audio.data) / 2 / audio.sample_rate

    def test_stops_shortly_after_the_speaker_pauses(self):
        audio, stream = self.record([20] * 5 + [3000] * 15, end_silence=0.9)
        self.assertEqual(stream.reads, 29)
        self.assertLess(self.seconds(audio), 3)

    def test_silence_returns_nothing(self):
        audio, stream = self.record([20] * 100, timeout=2)
        self.assertIsNone(audio)
        self.assertEqual(stream.reads, 20)

    def test_single_click_is_not_speech(self):
        audio, _ = self.record([20] * 3 + [5000] + [20] * 50, timeout=3)
        self.assertIsNone(audio)

    def test_short_wake_phrase_is_kept_at_least_the_minimum_length(self):
        audio, _ = self.record([20] * 30 + [3000] * 4, end_silence=0.5, min_seconds=2.0)
        self.assertAlmostEqual(self.seconds(audio), 2.0)

    def test_partial_audio_is_offered_while_speaking(self):
        seen = []
        self.record([20] * 3 + [3000] * 20, on_partial=seen.append)
        self.assertGreaterEqual(len(seen), 3)
        self.assertLess(len(seen[0].data), len(seen[-1].data))


if __name__ == "__main__":
    unittest.main()
