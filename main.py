"""Entrypoint for the Python Voice Recorder (GUI by default, or --cli mode)."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from recorder import VoiceRecorder, generate_filename, list_input_devices


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Python Voice Recorder (GUI & CLI)")
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Run in terminal/CLI mode instead of launching the GUI.",
    )
    parser.add_argument(
        "--list-devices",
        action="store_true",
        help="List available audio input devices and exit.",
    )
    parser.add_argument(
        "-d",
        "--duration",
        type=float,
        default=None,
        help="Recording duration in seconds (CLI mode). If omitted, press Enter to stop.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output WAV file path (CLI mode). Defaults to recordings/recording_<timestamp>.wav.",
    )
    parser.add_argument(
        "--device",
        type=int,
        default=None,
        help="Input device index (see --list-devices).",
    )
    parser.add_argument(
        "-r",
        "--sample-rate",
        type=int,
        default=44100,
        help="Sample rate in Hz (default: 44100).",
    )
    parser.add_argument(
        "-c",
        "--channels",
        type=int,
        default=1,
        choices=[1, 2],
        help="Number of audio channels: 1 (mono) or 2 (stereo). Default: 1.",
    )
    return parser.parse_args(argv)


def run_cli(args: argparse.Namespace) -> int:
    recorder = VoiceRecorder()
    output_path = args.output if args.output is not None else generate_filename()

    print(
        f"Starting recording (rate={args.sample_rate} Hz, channels={args.channels}, "
        f"device={'default' if args.device is None else args.device})..."
    )
    recorder.start(device=args.device, sample_rate=args.sample_rate, channels=args.channels)

    try:
        if args.duration is not None:
            end_time = time.monotonic() + args.duration
            while time.monotonic() < end_time:
                remaining = max(0.0, end_time - time.monotonic())
                level_bars = "#" * int(recorder.current_level * 20)
                print(
                    f"\rRecording: {recorder.elapsed_seconds:5.1f}s  [{level_bars:<20}]  "
                    f"({remaining:4.1f}s left)",
                    end="",
                    flush=True,
                )
                time.sleep(0.1)
            print()
        else:
            input("Recording... Press Enter to stop and save.\n")
    except KeyboardInterrupt:
        print("\nStopping recording...")
    finally:
        saved = recorder.stop(output_path=output_path)

    if saved is not None:
        print(f"Saved recording to: {saved.resolve()}")
        return 0
    print("No audio frames captured.", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.list_devices:
        devices = list_input_devices()
        if not devices:
            print("No audio input devices found.")
            return 1
        for dev in devices:
            print(dev.label)
        return 0

    if args.cli or args.duration is not None or args.output is not None:
        return run_cli(args)

    from gui import launch_gui

    launch_gui()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
