"""Unit tests for the Python Voice Recorder."""

from __future__ import annotations

import wave
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from gui import format_duration
from main import main
from recorder import RecorderState, VoiceRecorder, generate_filename, list_input_devices


class _DummyStream:
    """Minimal mock for sounddevice.InputStream."""

    def __init__(self, samplerate, channels, dtype, device, callback):
        self.samplerate = samplerate
        self.channels = channels
        self.dtype = dtype
        self.device = device
        self.callback = callback
        self.started = False
        self.stopped = False
        self.closed = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True


def test_recorder_lifecycle_and_wav_export(tmp_path: Path):
    created_streams: list[_DummyStream] = []

    def fake_input_stream(**kwargs):
        stream = _DummyStream(**kwargs)
        created_streams.append(stream)
        return stream

    with patch("recorder.sd.InputStream", side_effect=fake_input_stream):
        rec = VoiceRecorder()
        assert rec.state == RecorderState.IDLE
        assert rec.elapsed_seconds == 0.0
        assert rec.current_level == 0.0

        rec.start(device=1, sample_rate=16000, channels=1)
        assert rec.state == RecorderState.RECORDING
        assert len(created_streams) == 1
        stream = created_streams[0]
        assert stream.started is True

        # Simulate 8000 frames (0.5s at 16000 Hz)
        chunk1 = np.full((8000, 1), 8192, dtype=np.int16)
        stream.callback(chunk1, 8000, None, None)
        assert rec.elapsed_seconds == pytest.approx(0.5)
        assert rec.current_level == pytest.approx(0.5, rel=1e-2)

        # Pause should ignore incoming frames and zero out level
        rec.pause()
        assert rec.state == RecorderState.PAUSED
        assert rec.current_level == 0.0
        stream.callback(chunk1, 8000, None, None)
        assert rec.elapsed_seconds == pytest.approx(0.5)

        # Resume and capture another 0.5s
        rec.resume()
        assert rec.state == RecorderState.RECORDING
        stream.callback(chunk1, 8000, None, None)
        assert rec.elapsed_seconds == pytest.approx(1.0)

        out_file = tmp_path / "test_output.wav"
        saved = rec.stop(output_path=out_file)
        assert saved == out_file
        assert rec.state == RecorderState.IDLE
        assert stream.stopped is True
        assert stream.closed is True

        with wave.open(str(out_file), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 16000
            assert wf.getnframes() == 16000


def test_recorder_invalid_transitions():
    rec = VoiceRecorder()
    with pytest.raises(RuntimeError):
        rec.pause()
    with pytest.raises(RuntimeError):
        rec.resume()
    assert rec.stop() is None


def test_list_input_devices():
    fake_devices = [
        {"name": "Built-in Mic", "max_input_channels": 2, "default_samplerate": 44100.0, "hostapi": 0},
        {"name": "Speakers", "max_input_channels": 0, "default_samplerate": 48000.0, "hostapi": 0},
    ]
    fake_hostapis = [{"name": "MME"}]

    with (
        patch("recorder.sd.query_devices", return_value=fake_devices),
        patch("recorder.sd.query_hostapis", return_value=fake_hostapis),
        patch("recorder.sd.default", MagicMock(device=(0, 1))),
    ):
        devices = list_input_devices()
        assert len(devices) == 1
        assert devices[0].index == 0
        assert devices[0].is_default is True
        assert "Built-in Mic" in devices[0].label


def test_generate_filename_and_format_duration(tmp_path: Path):
    path = generate_filename(tmp_path, prefix="memo")
    assert path.parent == tmp_path
    assert path.name.startswith("memo_")
    assert path.suffix == ".wav"

    assert format_duration(0.0) == "00:00.0"
    assert format_duration(65.4) == "01:05.4"


def test_cli_list_devices(capsys):
    fake_devices = [
        {"name": "USB Mic", "max_input_channels": 1, "default_samplerate": 48000.0, "hostapi": 0},
    ]
    with (
        patch("recorder.sd.query_devices", return_value=fake_devices),
        patch("recorder.sd.query_hostapis", return_value=[{"name": "WASAPI"}]),
        patch("recorder.sd.default", MagicMock(device=(0, 0))),
    ):
        exit_code = main(["--list-devices"])
        assert exit_code == 0
        captured = capsys.readouterr()
        assert "USB Mic" in captured.out
