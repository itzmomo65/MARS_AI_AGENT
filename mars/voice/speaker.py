"""Local speaker-verification boundary with no raw-audio persistence.

This is a lightweight acoustic verifier, not a replacement for a dedicated
biometric-security product. It derives a normalized feature vector from PCM
audio, stores only its averaged representation, and compares future samples
with a configurable cosine threshold.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
from importlib import import_module
from pathlib import Path
from typing import Protocol

from mars.voice.interfaces import AudioChunk
from mars.paths import application_data_dir


@dataclass(frozen=True)
class SpeakerVerification:
    verified: bool
    score: float
    reason: str


class SpeakerVerifier(Protocol):
    def enroll_owner_voice(self, samples: list[AudioChunk]) -> None: ...
    def verify_speaker(self, audio: AudioChunk) -> SpeakerVerification: ...
    def is_enrolled(self) -> bool: ...
    def clear_owner_voice(self) -> None: ...


class LocalAcousticSpeakerVerifier:
    """Offline, dependency-free acoustic-profile verifier.

    The profile is deliberately limited to derived numeric features. It has no
    recordings, transcripts, names, or cloud calls. Thresholds must be tuned
    conservatively because this is probabilistic biometric matching.
    """
    version = 1

    def __init__(self, profile_path: str | Path | None = None, *, threshold: float = 0.90, minimum_samples: int = 3) -> None:
        if not 0.0 < threshold <= 1.0 or minimum_samples < 2:
            raise ValueError("Speaker verification threshold or sample count is invalid")
        self.profile_path = Path(profile_path or application_data_dir() / "owner_voice_profile.json")
        self.threshold, self.minimum_samples = threshold, minimum_samples

    def enroll_owner_voice(self, samples: list[AudioChunk]) -> None:
        if len(samples) < self.minimum_samples:
            raise ValueError(f"At least {self.minimum_samples} voice samples are required")
        vectors = [self._embedding(sample) for sample in samples]
        average = [sum(items) / len(items) for items in zip(*vectors)]
        profile = self._normalize(average)
        self.profile_path.parent.mkdir(parents=True, exist_ok=True)
        self.profile_path.write_text(json.dumps({"version": self.version, "embedding": profile}, separators=(",", ":")), encoding="utf-8")

    def validate_enrollment_sample(self, audio: AudioChunk) -> None:
        """Validate an in-memory enrollment sample without retaining it."""
        self._embedding(audio)

    def verify_speaker(self, audio: AudioChunk) -> SpeakerVerification:
        profile = self._profile()
        if profile is None:
            return SpeakerVerification(False, 0.0, "Owner voice is not enrolled")
        candidate = self._embedding(audio)
        score = max(-1.0, min(1.0, sum(left * right for left, right in zip(profile, candidate))))
        return SpeakerVerification(score >= self.threshold, score, "verified" if score >= self.threshold else "voice did not meet the owner threshold")

    def is_enrolled(self) -> bool:
        return self._profile() is not None

    def clear_owner_voice(self) -> None:
        if self.profile_path.exists():
            self.profile_path.unlink()

    def _profile(self) -> list[float] | None:
        try:
            value = json.loads(self.profile_path.read_text(encoding="utf-8"))
            embedding = value.get("embedding")
            if value.get("version") != self.version or not isinstance(embedding, list) or len(embedding) != 8:
                return None
            return self._normalize([float(item) for item in embedding])
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return None

    @staticmethod
    def _embedding(audio: AudioChunk) -> list[float]:
        if audio.sample_rate <= 0 or len(audio.data) < 640 or len(audio.data) % 2:
            raise ValueError("Audio sample is invalid or too short for speaker verification")
        samples = [int.from_bytes(audio.data[index:index + 2], "little", signed=True) / 32768.0 for index in range(0, len(audio.data), 2)]
        # Frame-level energy, dynamics, zero-crossing rate, and short-lag
        # autocorrelation capture voice characteristics without saving audio.
        frame = max(160, audio.sample_rate // 50)
        energies, crossings, dynamics, correlations = [], [], [], []
        for start in range(0, len(samples) - frame + 1, frame):
            values = samples[start:start + frame]
            energy = sum(value * value for value in values) / len(values)
            energies.append(math.log(energy + 1e-8))
            crossings.append(sum((values[i - 1] >= 0) != (values[i] >= 0) for i in range(1, len(values))) / len(values))
            dynamics.append(sum(abs(values[i] - values[i - 1]) for i in range(1, len(values))) / len(values))
            lag = min(max(1, audio.sample_rate // 200), len(values) // 2)
            denom = sum(value * value for value in values) + 1e-8
            correlations.append(sum(values[i] * values[i - lag] for i in range(lag, len(values))) / denom)
        if len(energies) < 2 or max(energies) - min(energies) < 0.02:
            raise ValueError(
                "No speech-like variation was detected. Speak the full prompted phrase "
                "at a normal volume while recording."
            )
        mean = lambda values: sum(values) / len(values)
        variance = lambda values: mean([(value - mean(values)) ** 2 for value in values])
        return LocalAcousticSpeakerVerifier._normalize([mean(energies), variance(energies), mean(crossings), variance(crossings), mean(dynamics), variance(dynamics), mean(correlations), variance(correlations)])

    @staticmethod
    def _normalize(values: list[float]) -> list[float]:
        magnitude = math.sqrt(sum(value * value for value in values))
        if magnitude <= 1e-12:
            raise ValueError("Speaker representation is invalid")
        return [value / magnitude for value in values]


class EcapaSpeakerVerifier:
    """Higher-precision local speaker verifier using SpeechBrain ECAPA-TDNN.

    Audio remains memory-only; only the normalized speaker embedding is
    persisted. The model is loaded lazily from the local SpeechBrain cache.
    """
    version = 2

    def __init__(self, profile_path: str | Path | None = None, *, threshold: float = 0.72, minimum_samples: int = 5, model_dir: str | Path | None = None) -> None:
        if not 0.0 < threshold <= 1.0 or minimum_samples < 3:
            raise ValueError("Speaker verification threshold or sample count is invalid")
        self.profile_path = Path(profile_path or application_data_dir() / "owner_voice_profile.json")
        self.threshold, self.minimum_samples = threshold, minimum_samples
        self.model_dir = Path(model_dir or application_data_dir().parent / "models" / "ecapa")
        self._model = None

    def _get_model(self):
        if self._model is None:
            try:
                classifier = import_module("speechbrain.inference.speaker").EncoderClassifier
                strategy = import_module("speechbrain.utils.fetching").LocalStrategy.COPY
                self._model = classifier.from_hparams(source="speechbrain/spkrec-ecapa-voxceleb", savedir=str(self.model_dir), run_opts={"device": "cpu"}, local_strategy=strategy)
            except Exception as error:
                # Keep the failure actionable in the packaged UI/logs.  The
                # outer verifier boundary intentionally fails closed, but
                # hiding the loader exception makes a valid enrolled profile
                # look like it disappeared.  Truncate and sanitize the detail
                # so no credentials or raw audio can be exposed.
                detail = f"{type(error).__name__}: {str(error).replace(chr(10), ' ')[:240]}"
                try:
                    diagnostic = application_data_dir().parent / "ecapa-diagnostic.json"
                    diagnostic.write_text(json.dumps({
                        "error_type": type(error).__name__,
                        "error": str(error).replace(chr(10), " ")[:240],
                        "model_dir": str(self.model_dir),
                        "model_files": sorted(item.name for item in self.model_dir.iterdir()) if self.model_dir.is_dir() else [],
                        "frozen": bool(getattr(__import__("sys"), "frozen", False)),
                    }, sort_keys=True) + "\n", encoding="utf-8")
                except Exception:
                    pass
                raise RuntimeError(f"ECAPA speaker model is unavailable locally ({detail})") from error
        return self._model

    def _embedding(self, audio: AudioChunk) -> list[float]:
        if audio.sample_rate <= 0 or len(audio.data) < 640 or len(audio.data) % 2:
            raise ValueError("Audio sample is invalid or too short for speaker verification")
        torch = import_module("torch")
        values = [int.from_bytes(audio.data[i:i + 2], "little", signed=True) / 32768.0 for i in range(0, len(audio.data), 2)]
        waveform = torch.tensor(values, dtype=torch.float32).unsqueeze(0)
        if audio.sample_rate != 16000:
            torchaudio = import_module("torchaudio")
            waveform = torchaudio.functional.resample(waveform, audio.sample_rate, 16000)
        with torch.no_grad():
            embedding = self._get_model().encode_batch(waveform).squeeze().cpu().tolist()
        return LocalAcousticSpeakerVerifier._normalize([float(value) for value in embedding])

    def enroll_owner_voice(self, samples: list[AudioChunk]) -> None:
        if len(samples) < self.minimum_samples:
            raise ValueError(f"At least {self.minimum_samples} voice samples are required")
        vectors = [self._embedding(sample) for sample in samples]
        profile = LocalAcousticSpeakerVerifier._normalize([sum(items) / len(items) for items in zip(*vectors)])
        self.profile_path.parent.mkdir(parents=True, exist_ok=True)
        self.profile_path.write_text(json.dumps({"version": self.version, "embedding": profile}, separators=(",", ":")), encoding="utf-8")

    def validate_enrollment_sample(self, audio: AudioChunk) -> None:
        self._embedding(audio)

    def _profile(self) -> list[float] | None:
        try:
            value = json.loads(self.profile_path.read_text(encoding="utf-8"))
            embedding = value.get("embedding")
            if value.get("version") != self.version or not isinstance(embedding, list) or len(embedding) < 64:
                return None
            return LocalAcousticSpeakerVerifier._normalize([float(item) for item in embedding])
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return None

    def is_enrolled(self) -> bool:
        return self._profile() is not None

    def clear_owner_voice(self) -> None:
        if self.profile_path.exists():
            self.profile_path.unlink()

    def verify_speaker(self, audio: AudioChunk) -> SpeakerVerification:
        profile = self._profile()
        if profile is None:
            return SpeakerVerification(False, 0.0, "Owner voice is not enrolled")
        candidate = self._embedding(audio)
        score = max(-1.0, min(1.0, sum(left * right for left, right in zip(profile, candidate))))
        return SpeakerVerification(score >= self.threshold, score, "verified" if score >= self.threshold else "voice did not meet the owner threshold")


def create_speaker_verifier(profile_path: str | Path | None, *, threshold: float, model: str = "legacy") -> SpeakerVerifier:
    if model.casefold() == "ecapa":
        try:
            verifier = EcapaSpeakerVerifier(profile_path, threshold=threshold)
            # Fail closed to the configured model; do not silently downgrade
            # biometric security when a high-precision model was requested.
            verifier._get_model()
            return verifier
        except Exception as error:
            detail = f"{type(error).__name__}: {str(error).replace(chr(10), ' ')[:240]}"
            raise RuntimeError(f"Configured ECAPA owner-voice model is unavailable ({detail})") from error
    return LocalAcousticSpeakerVerifier(profile_path, threshold=threshold)
