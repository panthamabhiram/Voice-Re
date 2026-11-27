"""Tkinter desktop GUI for the Python Voice Recorder."""

from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from recorder import (
    AudioDevice,
    AudioPlayer,
    RecorderState,
    VoiceRecorder,
    generate_filename,
    list_input_devices,
)

RECORDINGS_DIR = Path("recordings")

BG_MAIN = "#0f172a"
BG_CARD = "#1e293b"
BG_INPUT = "#334155"
FG_TEXT = "#f1f5f9"
FG_MUTED = "#94a3b8"
ACCENT_BLUE = "#38bdf8"
ACCENT_RED = "#ef4444"
ACCENT_AMBER = "#f59e0b"
ACCENT_GREEN = "#22c55e"


def format_duration(seconds: float) -> str:
    """Format elapsed seconds as MM:SS.d."""
    mins = int(seconds // 60)
    secs = seconds % 60
    return f"{mins:02d}:{secs:04.1f}"


class VoiceRecorderApp:
    """Main Tkinter window for recording, metering, and playing back WAV files."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Python Voice Recorder")
        self.root.geometry("560x620")
        self.root.minsize(500, 560)
        self.root.configure(bg=BG_MAIN)

        self.recorder = VoiceRecorder()
        self.player = AudioPlayer()
        self.devices: list[AudioDevice] = []
        self.recordings: list[Path] = []

        self._configure_styles()
        self._build_ui()
        self._refresh_devices()
        self._refresh_recordings()
        self._update_ui_state()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_loop()

    def _configure_styles(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Dark.TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_INPUT,
            foreground=FG_TEXT,
            arrowcolor=FG_TEXT,
            borderwidth=0,
        )

    def _build_ui(self) -> None:
        container = tk.Frame(self.root, bg=BG_MAIN, padx=20, pady=16)
        container.pack(fill=tk.BOTH, expand=True)

        # Header
        header = tk.Frame(container, bg=BG_MAIN)
        header.pack(fill=tk.X, pady=(0, 12))
        tk.Label(
            header,
            text="Voice Recorder",
            font=("Segoe UI", 20, "bold"),
            bg=BG_MAIN,
            fg=FG_TEXT,
        ).pack(side=tk.LEFT)
        self.status_badge = tk.Label(
            header,
            text="READY",
            font=("Segoe UI", 9, "bold"),
            bg=BG_INPUT,
            fg=ACCENT_BLUE,
            padx=10,
            pady=4,
        )
        self.status_badge.pack(side=tk.RIGHT)

        # Device & Audio Settings Card
        settings_card = tk.Frame(container, bg=BG_CARD, padx=14, pady=12)
        settings_card.pack(fill=tk.X, pady=(0, 12))

        dev_row = tk.Frame(settings_card, bg=BG_CARD)
        dev_row.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            dev_row,
            text="Input Device",
            font=("Segoe UI", 9, "bold"),
            bg=BG_CARD,
            fg=FG_MUTED,
        ).pack(anchor=tk.W)

        dev_select_row = tk.Frame(dev_row, bg=BG_CARD)
        dev_select_row.pack(fill=tk.X, pady=(4, 0))
        self.device_var = tk.StringVar()
        self.device_combo = ttk.Combobox(
            dev_select_row,
            textvariable=self.device_var,
            state="readonly",
            style="Dark.TCombobox",
        )
        self.device_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        self.refresh_btn = tk.Button(
            dev_select_row,
            text="Refresh",
            command=self._refresh_devices,
            bg=BG_INPUT,
            fg=FG_TEXT,
            activebackground=BG_MAIN,
            activeforeground=FG_TEXT,
            relief=tk.FLAT,
            padx=10,
            pady=3,
            cursor="hand2",
        )
        self.refresh_btn.pack(side=tk.RIGHT)

        opts_row = tk.Frame(settings_card, bg=BG_CARD)
        opts_row.pack(fill=tk.X)

        sr_frame = tk.Frame(opts_row, bg=BG_CARD)
        sr_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        tk.Label(
            sr_frame,
            text="Sample Rate (Hz)",
            font=("Segoe UI", 9, "bold"),
            bg=BG_CARD,
            fg=FG_MUTED,
        ).pack(anchor=tk.W)
        self.sample_rate_var = tk.StringVar(value="44100")
        self.sample_rate_combo = ttk.Combobox(
            sr_frame,
            textvariable=self.sample_rate_var,
            values=["16000", "22050", "44100", "48000"],
            state="readonly",
            style="Dark.TCombobox",
        )
        self.sample_rate_combo.pack(fill=tk.X, pady=(4, 0))

        ch_frame = tk.Frame(opts_row, bg=BG_CARD)
        ch_frame.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(
            ch_frame,
            text="Channels",
            font=("Segoe UI", 9, "bold"),
            bg=BG_CARD,
            fg=FG_MUTED,
        ).pack(anchor=tk.W)
        self.channels_var = tk.StringVar(value="1 (Mono)")
        self.channels_combo = ttk.Combobox(
            ch_frame,
            textvariable=self.channels_var,
            values=["1 (Mono)", "2 (Stereo)"],
            state="readonly",
            style="Dark.TCombobox",
        )
        self.channels_combo.pack(fill=tk.X, pady=(4, 0))

        # Timer & Meter Card
        meter_card = tk.Frame(container, bg=BG_CARD, padx=14, pady=16)
        meter_card.pack(fill=tk.X, pady=(0, 12))

        self.timer_label = tk.Label(
            meter_card,
            text="00:00.0",
            font=("Consolas", 36, "bold"),
            bg=BG_CARD,
            fg=FG_TEXT,
        )
        self.timer_label.pack(pady=(0, 10))

        self.level_canvas = tk.Canvas(
            meter_card,
            height=18,
            bg=BG_MAIN,
            highlightthickness=0,
        )
        self.level_canvas.pack(fill=tk.X, pady=(0, 14))
        self._level_rect = self.level_canvas.create_rectangle(0, 0, 0, 18, fill=ACCENT_GREEN, width=0)

        # Control Buttons
        btn_row = tk.Frame(meter_card, bg=BG_CARD)
        btn_row.pack(fill=tk.X)

        self.record_btn = tk.Button(
            btn_row,
            text="Record",
            command=self._on_record,
            font=("Segoe UI", 11, "bold"),
            bg=ACCENT_RED,
            fg="#ffffff",
            activebackground="#dc2626",
            activeforeground="#ffffff",
            relief=tk.FLAT,
            pady=8,
            cursor="hand2",
        )
        self.record_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))

        self.pause_btn = tk.Button(
            btn_row,
            text="Pause",
            command=self._on_pause_resume,
            font=("Segoe UI", 11, "bold"),
            bg=ACCENT_AMBER,
            fg="#0f172a",
            activebackground="#d97706",
            activeforeground="#0f172a",
            relief=tk.FLAT,
            pady=8,
            cursor="hand2",
        )
        self.pause_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)

        self.stop_btn = tk.Button(
            btn_row,
            text="Stop & Save",
            command=self._on_stop,
            font=("Segoe UI", 11, "bold"),
            bg=ACCENT_BLUE,
            fg="#0f172a",
            activebackground="#0284c7",
            activeforeground="#ffffff",
            relief=tk.FLAT,
            pady=8,
            cursor="hand2",
        )
        self.stop_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))

        # Saved Recordings Card
        list_card = tk.Frame(container, bg=BG_CARD, padx=14, pady=12)
        list_card.pack(fill=tk.BOTH, expand=True)

        list_header = tk.Frame(list_card, bg=BG_CARD)
        list_header.pack(fill=tk.X, pady=(0, 6))
        tk.Label(
            list_header,
            text="Saved Recordings",
            font=("Segoe UI", 10, "bold"),
            bg=BG_CARD,
            fg=FG_TEXT,
        ).pack(side=tk.LEFT)

        tk.Button(
            list_header,
            text="Open Folder",
            command=self._open_recordings_folder,
            bg=BG_INPUT,
            fg=FG_TEXT,
            relief=tk.FLAT,
            font=("Segoe UI", 8),
            padx=8,
            pady=2,
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        list_frame = tk.Frame(list_card, bg=BG_CARD)
        list_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        scrollbar = tk.Scrollbar(list_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.recordings_listbox = tk.Listbox(
            list_frame,
            bg=BG_MAIN,
            fg=FG_TEXT,
            selectbackground=ACCENT_BLUE,
            selectforeground="#0f172a",
            relief=tk.FLAT,
            font=("Consolas", 10),
            yscrollcommand=scrollbar.set,
        )
        self.recordings_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.recordings_listbox.yview)

        action_row = tk.Frame(list_card, bg=BG_CARD)
        action_row.pack(fill=tk.X)

        self.play_btn = tk.Button(
            action_row,
            text="Play Selected",
            command=self._on_play_stop,
            bg=ACCENT_GREEN,
            fg="#0f172a",
            font=("Segoe UI", 9, "bold"),
            relief=tk.FLAT,
            pady=6,
            cursor="hand2",
        )
        self.play_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))

        self.save_as_btn = tk.Button(
            action_row,
            text="Save Copy As...",
            command=self._on_save_as,
            bg=BG_INPUT,
            fg=FG_TEXT,
            font=("Segoe UI", 9),
            relief=tk.FLAT,
            pady=6,
            cursor="hand2",
        )
        self.save_as_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)

        self.delete_btn = tk.Button(
            action_row,
            text="Delete",
            command=self._on_delete,
            bg=BG_INPUT,
            fg=ACCENT_RED,
            font=("Segoe UI", 9),
            relief=tk.FLAT,
            pady=6,
            cursor="hand2",
        )
        self.delete_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))

    def _refresh_devices(self) -> None:
        try:
            self.devices = list_input_devices()
        except Exception as exc:
            messagebox.showerror("Audio Device Error", f"Failed to list input devices:\n{exc}")
            self.devices = []

        labels = [d.label for d in self.devices]
        self.device_combo["values"] = labels
        if labels:
            default_idx = next((i for i, d in enumerate(self.devices) if d.is_default), 0)
            self.device_combo.current(default_idx)
        else:
            self.device_var.set("No input devices found")

    def _selected_device_index(self) -> Optional[int]:
        idx = self.device_combo.current()
        if 0 <= idx < len(self.devices):
            return self.devices[idx].index
        return None

    def _refresh_recordings(self) -> None:
        RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
        self.recordings = sorted(
            RECORDINGS_DIR.glob("*.wav"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        self.recordings_listbox.delete(0, tk.END)
        for path in self.recordings:
            size_kb = path.stat().st_size / 1024.0
            self.recordings_listbox.insert(tk.END, f"{path.name}  ({size_kb:.1f} KB)")
        if self.recordings:
            self.recordings_listbox.selection_set(0)

    def _selected_recording(self) -> Optional[Path]:
        selection = self.recordings_listbox.curselection()
        if not selection:
            return None
        idx = selection[0]
        if 0 <= idx < len(self.recordings):
            return self.recordings[idx]
        return None

    def _on_record(self) -> None:
        if self.player.is_playing:
            self.player.stop()

        device_idx = self._selected_device_index()
        if device_idx is None:
            messagebox.showwarning("No Input Device", "Please select a valid microphone input device.")
            return

        sample_rate = int(self.sample_rate_var.get())
        channels = 2 if self.channels_var.get().startswith("2") else 1

        try:
            self.recorder.start(device=device_idx, sample_rate=sample_rate, channels=channels)
        except Exception as exc:
            messagebox.showerror("Recording Error", f"Could not start recording:\n{exc}")
            return

        self._update_ui_state()

    def _on_pause_resume(self) -> None:
        state = self.recorder.state
        if state == RecorderState.RECORDING:
            self.recorder.pause()
        elif state == RecorderState.PAUSED:
            self.recorder.resume()
        self._update_ui_state()

    def _on_stop(self) -> None:
        output_path = generate_filename(RECORDINGS_DIR)
        try:
            saved = self.recorder.stop(output_path=output_path)
        except Exception as exc:
            messagebox.showerror("Save Error", f"Failed to save recording:\n{exc}")
            saved = None

        self._update_ui_state()
        if saved is not None:
            self._refresh_recordings()

    def _on_play_stop(self) -> None:
        if self.player.is_playing:
            self.player.stop()
            self._update_ui_state()
            return

        target = self._selected_recording()
        if target is None:
            messagebox.showinfo("No Selection", "Select a recording from the list to play.")
            return

        try:
            self.player.play(target, on_finished=lambda: self.root.after(0, self._update_ui_state))
        except Exception as exc:
            messagebox.showerror("Playback Error", f"Failed to play file:\n{exc}")
        self._update_ui_state()

    def _on_save_as(self) -> None:
        target = self._selected_recording()
        if target is None:
            messagebox.showinfo("No Selection", "Select a recording to export.")
            return
        dest = filedialog.asksaveasfilename(
            defaultextension=".wav",
            initialfile=target.name,
            filetypes=[("WAV Audio", "*.wav")],
        )
        if dest:
            Path(dest).write_bytes(target.read_bytes())

    def _on_delete(self) -> None:
        target = self._selected_recording()
        if target is None:
            return
        if messagebox.askyesno("Delete Recording", f"Delete {target.name}?"):
            if self.player.is_playing:
                self.player.stop()
            target.unlink(missing_ok=True)
            self._refresh_recordings()

    def _open_recordings_folder(self) -> None:
        RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
        path_str = str(RECORDINGS_DIR.resolve())
        if sys.platform == "win32":
            os.startfile(path_str)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path_str])
        else:
            subprocess.Popen(["xdg-open", path_str])

    def _update_ui_state(self) -> None:
        state = self.recorder.state
        is_idle = state == RecorderState.IDLE
        is_recording = state == RecorderState.RECORDING
        is_paused = state == RecorderState.PAUSED

        self.record_btn.config(state=tk.NORMAL if is_idle else tk.DISABLED)
        self.pause_btn.config(
            state=tk.DISABLED if is_idle else tk.NORMAL,
            text="Resume" if is_paused else "Pause",
        )
        self.stop_btn.config(state=tk.DISABLED if is_idle else tk.NORMAL)

        combo_state = "readonly" if is_idle else tk.DISABLED
        self.device_combo.config(state=combo_state)
        self.sample_rate_combo.config(state=combo_state)
        self.channels_combo.config(state=combo_state)
        self.refresh_btn.config(state=tk.NORMAL if is_idle else tk.DISABLED)

        if is_recording:
            self.status_badge.config(text="RECORDING", fg=ACCENT_RED)
        elif is_paused:
            self.status_badge.config(text="PAUSED", fg=ACCENT_AMBER)
        else:
            self.status_badge.config(text="READY", fg=ACCENT_BLUE)

        self.play_btn.config(
            text="Stop Playback" if self.player.is_playing else "Play Selected",
            bg=ACCENT_AMBER if self.player.is_playing else ACCENT_GREEN,
        )

    def _poll_loop(self) -> None:
        self.timer_label.config(text=format_duration(self.recorder.elapsed_seconds))
        level = self.recorder.current_level
        width = max(1, self.level_canvas.winfo_width())
        bar_width = int(width * level)
        color = ACCENT_RED if level > 0.8 else (ACCENT_AMBER if level > 0.5 else ACCENT_GREEN)
        self.level_canvas.coords(self._level_rect, 0, 0, bar_width, 18)
        self.level_canvas.itemconfig(self._level_rect, fill=color)
        self.root.after(50, self._poll_loop)

    def _on_close(self) -> None:
        if self.recorder.state != RecorderState.IDLE:
            self.recorder.stop()
        if self.player.is_playing:
            self.player.stop()
        self.root.destroy()


def launch_gui() -> None:
    """Start the Tkinter Voice Recorder GUI."""
    root = tk.Tk()
    VoiceRecorderApp(root)
    root.mainloop()
