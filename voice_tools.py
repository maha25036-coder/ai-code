import importlib
import math
import os
import time
import wave
from array import array
from collections import deque
from pathlib import Path


class VoiceRuntimeError(RuntimeError):
    pass


def _require_module(name: str):
    try:
        return importlib.import_module(name)
    except Exception as exc:
        raise VoiceRuntimeError(
            f"Missing dependency '{name}'. Install requirements again to enable voice features."
        ) from exc


def ensure_audio_dir() -> Path:
    root = Path("storage") / "audio"
    root.mkdir(parents=True, exist_ok=True)
    return root


def ensure_voice_model_dir() -> Path:
    root = Path("storage") / "models" / "faster-whisper"
    root.mkdir(parents=True, exist_ok=True)
    return root


def clean_text_for_speech(text: str) -> str:
    value = (text or "").strip()
    if not value:
        return ""
    replacements = {
        "```": " ",
        "`": "",
        "<br>": "\n",
        "<br/>": "\n",
        "<br />": "\n",
    }
    for src, target in replacements.items():
        value = value.replace(src, target)
    while "<" in value and ">" in value:
        start = value.find("<")
        end = value.find(">", start)
        if end == -1:
            break
        value = value[:start] + " " + value[end + 1:]
    lines = []
    for line in value.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("$ ") or stripped.startswith("exit_code="):
            continue
        lines.append(stripped)
    return "\n".join(lines).strip()


def _safe_decode_text(value: str) -> str:
    text = (value or "").strip()
    return " ".join(text.split())


def _looks_like_repetition_noise(text: str) -> bool:
    words = [part for part in _safe_decode_text(text).split(" ") if part]
    if len(words) < 8:
        return False
    unique = set(words)
    if len(unique) == 1:
        return True
    if len(unique) <= 2 and len(words) >= 14:
        top_count = max(words.count(word) for word in unique)
        if top_count / len(words) >= 0.75:
            return True
    streak = 1
    longest = 1
    for index in range(1, len(words)):
        if words[index] == words[index - 1]:
            streak += 1
            longest = max(longest, streak)
        else:
            streak = 1
    return longest >= 6


class VoiceCaptureSession:
    def __init__(self, settings: dict, stop_flag=None):
        self.settings = settings
        self.stop_flag = stop_flag or (lambda: False)
        self.sample_rate = int(settings.get("voice_sample_rate", 16000))
        self.channels = 1
        self.threshold = int(settings.get("voice_silence_threshold", 700))
        self.silence_seconds = float(settings.get("voice_silence_seconds", 1.0))
        self.max_seconds = float(settings.get("voice_max_record_seconds", 20))
        self.start_timeout = float(settings.get("voice_start_timeout", 8))
        self.min_speech_seconds = float(settings.get("voice_min_speech_seconds", 0.35))
        self.blocksize = int(self.sample_rate * 0.03)
        self.preroll_seconds = float(settings.get("voice_preroll_seconds", 0.45))

    def capture_to_wav(self, output_path: str) -> str:
        sounddevice = _require_module("sounddevice")
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        chunks: list[bytes] = []
        captured_frames: list[bytes] = []
        preroll_chunks = max(1, int(self.preroll_seconds / 0.03))
        preroll_buffer = deque(maxlen=preroll_chunks)
        speech_started = False
        started_wait = time.time()
        speech_started_at = 0.0
        last_voice_at = 0.0

        def callback(indata, frames, time_info, status):
            del frames, time_info, status
            chunks.append(bytes(indata))

        with sounddevice.RawInputStream(
            samplerate=self.sample_rate,
            blocksize=self.blocksize,
            channels=self.channels,
            dtype="int16",
            callback=callback,
        ):
            while True:
                if self.stop_flag():
                    raise VoiceRuntimeError("Voice capture cancelled.")
                if chunks:
                    data = chunks.pop(0)
                    preroll_buffer.append(data)
                    rms = self._rms_level(data)
                    now = time.time()
                    if not speech_started:
                        if rms >= self.threshold:
                            speech_started = True
                            speech_started_at = now
                            last_voice_at = now
                            captured_frames.extend(preroll_buffer)
                            captured_frames.append(data)
                        elif now - started_wait >= self.start_timeout:
                            raise VoiceRuntimeError("No speech detected from microphone.")
                    else:
                        captured_frames.append(data)
                        if rms >= self.threshold:
                            last_voice_at = now
                        if (
                            now - speech_started_at >= self.min_speech_seconds
                            and now - last_voice_at >= self.silence_seconds
                        ):
                            break
                        if now - speech_started_at >= self.max_seconds:
                            break
                time.sleep(0.01)

        audio_frames = self._normalize_audio(b"".join(captured_frames))
        if not audio_frames:
            raise VoiceRuntimeError("No usable audio was captured.")
        with wave.open(str(output), "wb") as wav_file:
            wav_file.setnchannels(self.channels)
            wav_file.setsampwidth(2)
            wav_file.setframerate(self.sample_rate)
            wav_file.writeframes(audio_frames)
        return str(output)

    def _rms_level(self, data: bytes) -> int:
        samples = array("h")
        samples.frombytes(data)
        if not samples:
            return 0
        square_sum = sum(sample * sample for sample in samples)
        return int(math.sqrt(square_sum / len(samples)))

    def _normalize_audio(self, data: bytes) -> bytes:
        samples = array("h")
        samples.frombytes(data)
        if not samples:
            return data
        peak = max(abs(sample) for sample in samples) or 1
        target_peak = int(self.settings.get("voice_target_peak", 12000))
        gain = min(float(self.settings.get("voice_max_gain", 4.0)), target_peak / peak)
        if gain <= 1.05:
            return data
        boosted = array("h")
        for sample in samples:
            value = int(sample * gain)
            if value > 32767:
                value = 32767
            elif value < -32768:
                value = -32768
            boosted.append(value)
        return boosted.tobytes()


class SpeechTranscriber:
    _models = {}

    def __init__(self, settings: dict):
        self.settings = settings

    @classmethod
    def cache_key_for(cls, settings: dict):
        return (
            settings.get("voice_stt_model", "base"),
            settings.get("voice_compute_type", "int8"),
            settings.get("voice_device", "cpu"),
        )

    @classmethod
    def is_loaded(cls, settings: dict) -> bool:
        return cls.cache_key_for(settings) in cls._models

    def _get_model(self):
        faster_whisper = _require_module("faster_whisper")
        model_name = self.settings.get("voice_stt_model", "base")
        cache_key = self.cache_key_for(self.settings)
        if cache_key not in self._models:
            self._models[cache_key] = faster_whisper.WhisperModel(
                model_name,
                device=self.settings.get("voice_device", "cpu"),
                compute_type=self.settings.get("voice_compute_type", "int8"),
                cpu_threads=int(self.settings.get("voice_cpu_threads", max(1, (os.cpu_count() or 4) - 1))),
                num_workers=int(self.settings.get("voice_num_workers", 2)),
                download_root=str(ensure_voice_model_dir()),
            )
        return self._models[cache_key]

    def warmup(self):
        self._get_model()

    def transcribe_file(self, audio_path: str) -> str:
        model = self._get_model()
        attempts = [
            {
                "language": self.settings.get("voice_language", "ar"),
                "beam_size": int(self.settings.get("voice_beam_size", 5)),
                "best_of": int(self.settings.get("voice_best_of", 5)),
                "temperature": float(self.settings.get("voice_temperature", 0.0)),
                "condition_on_previous_text": False,
                "vad_filter": bool(self.settings.get("voice_vad_filter", True)),
                "initial_prompt": self.settings.get(
                    "voice_initial_prompt",
                    "المتكلم يتحدث بالمصري العامية. اكتب الكلام حرفيا كما قيل بدون تلخيص أو تصحيح أو إعادة صياغة. لو الصوت غير واضح اكتب أقل قدر ممكن ولا تخمن."
                ),
                "no_speech_threshold": 0.45,
                "compression_ratio_threshold": 2.0,
                "log_prob_threshold": -0.8,
            },
            {
                "language": self.settings.get("voice_language", "ar"),
                "beam_size": 6,
                "best_of": 6,
                "temperature": 0.0,
                "condition_on_previous_text": False,
                "vad_filter": True,
                "initial_prompt": None,
                "no_speech_threshold": 0.25,
                "compression_ratio_threshold": 2.0,
                "log_prob_threshold": -1.0,
            },
            {
                "language": None,
                "beam_size": 5,
                "best_of": 5,
                "temperature": 0.2,
                "condition_on_previous_text": False,
                "vad_filter": True,
                "initial_prompt": None,
                "no_speech_threshold": 0.2,
                "compression_ratio_threshold": 2.0,
                "log_prob_threshold": -1.0,
            },
        ]
        last_detected = "unknown"
        for options in attempts:
            segments, info = model.transcribe(audio_path, **options)
            text = _safe_decode_text(" ".join((segment.text or "").strip() for segment in segments))
            last_detected = getattr(info, "language", None) or last_detected
            if text and not _looks_like_repetition_noise(text):
                return text
        raise VoiceRuntimeError(f"Speech was not understood. detected_language={last_detected}")


class SpeechSynthesizer:
    def __init__(self, settings: dict):
        self.settings = settings
        self.engine = None

    def speak(self, text: str) -> None:
        value = clean_text_for_speech(text)
        if not value:
            return
        pyttsx3 = _require_module("pyttsx3")
        self.engine = pyttsx3.init()
        engine = self.engine
        engine.setProperty("rate", int(self.settings.get("voice_tts_rate", 175)))
        engine.setProperty("volume", float(self.settings.get("voice_tts_volume", 1.0)))
        preferred = str(self.settings.get("voice_tts_voice_hint", "arab")).lower()
        for voice in engine.getProperty("voices") or []:
            descriptor = " ".join(
                [
                    str(getattr(voice, "id", "")),
                    str(getattr(voice, "name", "")),
                ]
            ).lower()
            if preferred and preferred in descriptor:
                engine.setProperty("voice", voice.id)
                break
        engine.say(value)
        engine.runAndWait()

    def stop(self) -> None:
        if self.engine is not None:
            try:
                self.engine.stop()
            except Exception:
                pass
