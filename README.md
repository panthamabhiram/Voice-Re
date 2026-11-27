# Python Voice Recorder

A desktop and CLI voice recorder built with Python, `sounddevice`, `numpy`, and `tkinter`.

## Features

- **Desktop GUI (`tkinter`)**:
  - Select microphone input device, sample rate (`16000`, `22050`, `44100`, `48000` Hz), and channels (Mono / Stereo).
  - Real-time elapsed timer and live RMS audio level meter.
  - **Record**, **Pause / Resume**, and **Stop & Save** controls.
  - Built-in **Saved Recordings** browser with **Play / Stop**, **Save Copy As...**, **Delete**, and **Open Folder**.
- **CLI Mode**:
  - List input devices, record for a fixed duration or until `Enter` is pressed, and save 16-bit PCM `.wav` files.

## Setup

```bash
pip install -r requirements.txt
```

## Usage

### Launch GUI
```bash
python main.py
```

### CLI Mode
```bash
# List available microphone input devices
python main.py --list-devices

# Record until you press Enter
python main.py --cli

# Record for 5 seconds to a specific file
python main.py --cli --duration 5 --output my_note.wav
```

## Running Tests

```bash
python -m pytest -v
```
# Voice-Re
