"""Core audio recording and playback engine built on sounddevice and wave."""

from __future__ import annotations

import datetime
import enum
import threading
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import sounddevice as sd


class RecorderState(enum.Enum):
    """Lifecycle states for VoiceRecorder."""

    IDLE = "idle"
    RECORDING = "recording"
    PAUSED = "paused"


@dataclass(frozen=True)
class AudioDevice:
    """Represents an available audio input device."""

    index: int
    name: str
    max_input_channels: int
    default_samplerate: float
    hostapi_name: str
    is_default: bool = False

    @property
    def label(self) -> str:
        """Human-readable label for UI dropdowns and CLI listings."""
        prefix = "* " if self.is_default else ""
        return f"{prefix}[{self.index}] {self.name} ({self.hostapi_name})"


def list_input_devices() -> list[AudioDevice]:
    """Return all available audio input devices."""
    devices = sd.query_devices()
    hostapis = sd.query_hostapis()
    default_input = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device

    result: list[AudioDevice] = []
    for idx, dev in enumerate(devices):
        if dev["max_input_channels"] > 0:
            hostapi_idx = dev.get("hostapi", 0)
            hostapi_name = (
                hostapis[hostapi_idx]["name"]
                if 0 <= hostapi_idx < len(hostapis)
                else "Unknown"
            )
            result.append(
                AudioDevice(
                    index=idx,
                    name=dev["name"],
                    max_input_channels=int(dev["max_input_channels"]),
                    default_samplerate=float(dev["default_samplerate"]),
                    hostapi_name=hostapi_name,
                    is_default=(idx == default_input),
                )
            )
    return result


def generate_filename(directory: Path | str = "recordings", prefix: str = "recording") -> Path:
    """Generate a timestamped WAV file path inside `directory`."""
    target_dir = Path(directory)
    target_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return target_dir / f"{prefix}_{timestamp}.wav"


class VoiceRecorder:
    """Thread-safe microphone recorder with pause/resume, live level metering, and WAV export."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = RecorderState.IDLE
        self._stream: Optional[sd.InputStream] = None
        self._frames: list[np.ndarray] = []
        self._total_frames: int = 0
        self._sample_rate: int = 44100
        self._channels: int = 1
        self._current_level: float = 0.0

    @property
    def state(self) -> RecorderState:
        with self._lock:
            return self._state

    @property
    def sample_rate(self) -> int:
        with self._lock:
            return self._sample_rate

    @property
    def channels(self) -> int:
        with self._lock:
            return self._channels

    @property
    def elapsed_seconds(self) -> float:
        """Exact recorded duration in seconds based on captured audio frames."""
        with self._lock:
            if self._sample_rate <= 0:
                return 0.0
            return self._total_frames / float(self._sample_rate)

    @property
    def current_level(self) -> float:
        """Normalized RMS input level in [0.0, 1.0]."""
        with self._lock:
            if self._state != RecorderState.RECORDING:
                return 0.0
            return self._current_level

    def _audio_callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: object,
        status: sd.CallbackFlags,
    ) -> None:
        """Sounddevice input stream callback."""
        with self._lock:
            if self._state != RecorderState.RECORDING:
                return
            chunk = indata.copy()
            self._frames.append(chunk)
            self._total_frames += frames

            # Compute normalized RMS level for 16-bit PCM range [-32768, 32767]
            rms = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
            normalized = min(1.0, rms / 16384.0)
            self._current_level = normalized

    def start(
        self,
        device: Optional[int] = None,
        sample_rate: int = 44100,
        channels: int = 1,
    ) -> None:
        """Start a new recording session."""
        with self._lock:
            if self._state != RecorderState.IDLE:
                raise RuntimeError("Recorder is already active. Stop before starting a new session.")

            self._sample_rate = int(sample_rate)
            self._channels = int(channels)
            self._frames = []
            self._total_frames = 0
            self._current_level = 0.0

            stream = sd.InputStream(
                samplerate=self._sample_rate,
                channels=self._channels,
                dtype="int16",
                device=device,
                callback=self._audio_callback,
            )
            stream.start()
            self._stream = stream
            self._state = RecorderState.RECORDING

    def pause(self) -> None:
        """Pause an active recording."""
        with self._lock:
            if self._state != RecorderState.RECORDING:
                raise RuntimeError("Cannot pause when not recording.")
            self._state = RecorderState.PAUSED
            self._current_level = 0.0

    def resume(self) -> None:
        """Resume a paused recording."""
        with self._lock:
            if self._state != RecorderState.PAUSED:
                raise RuntimeError("Cannot resume when not paused.")
            self._state = RecorderState.RECORDING

    def stop(self, output_path: Optional[Path | str] = None) -> Optional[Path]:
        """Stop recording and optionally save the captured audio as a 16-bit PCM WAV file."""
        with self._lock:
            if self._state == RecorderState.IDLE:
                return None

            stream = self._stream
            self._stream = None
            self._state = RecorderState.IDLE
            self._current_level = 0.0
            frames = list(self._frames)
            sample_rate = self._sample_rate
            channels = self._channels

        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()

        if not frames:
            return None

        audio_data = np.concatenate(frames, axis=0)
        target = Path(output_path) if output_path is not None else generate_filename()
        target.parent.mkdir(parents=True, exist_ok=True)

        with wave.open(str(target), "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)  # 16-bit PCM
            wf.setframerate(sample_rate)
            wf.writeframes(audio_data.tobytes())

        return target


class AudioPlayer:
    """Simple non-blocking WAV file player using sounddevice."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._playing = False
        self._thread: Optional[threading.Thread] = None

    @property
    def is_playing(self) -> bool:
        with self._lock:
            return self._playing

    def play(self, file_path: Path | str, on_finished: Optional[callable] = None) -> None:
        """Play a WAV file asynchronously."""
        self.stop()
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Audio file not found: {path}")

        with wave.open(str(path), "rb") as wf:
            channels = wf.getnchannels()
            sample_rate = wf.getframerate()
            sampwidth = wf.getsampwidth()
            raw_frames = wf.readframes(wf.getnframes())

        if sampwidth == 2:
            dtype = np.int16
        elif sampwidth == 1:
            dtype = np.uint8
        elif sampwidth == 4:
            dtype = np.int32
        else:
            raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")

        audio = np.frombuffer(raw_frames, dtype=dtype)
        if channels > 1:
            audio = audio.reshape(-1, channels)

        def _worker() -> None:
            try:
                sd.play(audio, samplerate=sample_rate)
                sd.wait()
            finally:
                with self._lock:
                    self._playing = False
                if on_finished is not None:
                    on_finished()

        with self._lock:
            self._playing = True
            self._thread = threading.Thread(target=_worker, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Stop any active playback."""
        sd.stop()
        with self._lock:
            self._playing = False
