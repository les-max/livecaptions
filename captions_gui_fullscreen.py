#!/usr/bin/env python3
"""
Live Captioning App — Raspberry Pi 1024x600 Touchscreen
Dark grey background with blue/orange buttons, Open Sans font.
Requires GEMINI_API_KEY in a .env file or environment variable.
"""

import audioop
import base64
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import font as tkfont
import urllib.request
import urllib.error
import json
import time
import re

# ── Load .env if present ───────────────────────────────────────────────────────
_env_path = os.path.join(os.path.dirname(__file__), ".env")
if os.path.exists(_env_path):
    with open(_env_path) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _v = _line.split("=", 1)
                os.environ.setdefault(_k.strip(), _v.strip())

# ── Configuration ──────────────────────────────────────────────────────────────
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
if not GEMINI_API_KEY:
    print("Error: GEMINI_API_KEY not set. Copy .env.example to .env and add your key.")
    sys.exit(1)
CHUNK_SECONDS     = 4
SAMPLE_RATE       = 48000
CHANNELS          = 1
AUDIO_DEVICE      = "default"
WINDOW_W          = 1024
WINDOW_H          = 600
FONT_SIZES        = [24, 32, 42, 54]
DEFAULT_SIZE      = 2
MAX_LINES         = 50
SILENCE_THRESHOLD = 300

JUNK = {
    "EMPTY", "Empty", "empty",
    "}", "]", "[", "{", ".", ",", "-", "...", "[ ]", "[ Silence ]",
    "[silence]", "(silence)", "[BLANK_AUDIO]", "[no speech]", "[ Blank audio ]",
    "No speech detected", "No speech detected.", "No audio detected",
    "No audio detected."
}
PROMPT_WORDS = ["transcribe", "commentary", "punctuation", "spoken words"]

# ── Dark Grey Palette ──────────────────────────────────────────────────────────
BG           = "#2b2d30"
TOOLBAR_BG   = "#222426"
TEXT_CURRENT = "#f0f0f0"
TEXT_OLD     = "#505560"
DIVIDER      = "#3a3d42"

BTN_BLUE     = "#2563eb"
BTN_BLUE_HV  = "#1d4ed8"
BTN_ORANGE   = "#ea6c1e"
BTN_ORANGE_HV= "#d05a0e"
BTN_GREY     = "#3d4147"
BTN_GREY_HV  = "#4a5058"
BTN_GREY_FG  = "#e0e2e6"

START_CLR    = "#4ade80"
ACCENT       = "#2563eb"
STATUS_CLR   = "#6b7280"
TITLE_CLR    = "#f0f0f0"

BTN_H        = 68
BTN_FONT     = "Open Sans"
CAPTION_FONT = "Open Sans"


# ── Rounded Button ─────────────────────────────────────────────────────────────
class RoundBtn:
    def __init__(self, parent, text, command, w=160, h=BTN_H, r=16,
                 bg=BTN_GREY, hover=BTN_GREY_HV, fg=BTN_GREY_FG,
                 parent_bg=TOOLBAR_BG, font=None):
        self._bg        = bg
        self._hover     = hover
        self._fg        = fg
        self._text      = text
        self._cmd       = command
        self._w         = w
        self._h         = h
        self._r         = r
        self._font      = font or tkfont.Font(family=BTN_FONT, size=15, weight="bold")
        self._enabled   = True
        self._parent_bg = parent_bg

        self.canvas = tk.Canvas(parent, width=w, height=h,
                                bg=parent_bg, highlightthickness=0, bd=0)

        self.canvas.bind("<Enter>",           lambda e: self._draw(self._hover) if self._enabled else None)
        self.canvas.bind("<Leave>",           lambda e: self._draw(self._bg)    if self._enabled else None)
        self.canvas.bind("<Button-1>",        lambda e: self._click())
        self.canvas.bind("<ButtonRelease-1>", lambda e: self._draw(self._bg)    if self._enabled else None)

        self.canvas.after(10, lambda: self._draw(self._bg))

    def pack(self, **kwargs):
        self.canvas.pack(**kwargs)

    def _draw(self, fill):
        self.canvas.delete("all")
        w, h, r = self._w, self._h, self._r
        for x, y, s in [(0, 0, 90), (w-2*r, 0, 0), (0, h-2*r, 180), (w-2*r, h-2*r, 270)]:
            self.canvas.create_arc(x, y, x+2*r, y+2*r,
                                   start=s, extent=90,
                                   fill=fill, outline=fill)
        self.canvas.create_rectangle(r, 0, w-r, h, fill=fill, outline=fill)
        self.canvas.create_rectangle(0, r, w, h-r, fill=fill, outline=fill)
        self.canvas.create_text(w//2, h//2, text=self._text,
                                fill=self._fg, font=self._font, anchor="center")

    def set_text(self, text, fg=None, bg=None, hover=None):
        if fg:    self._fg    = fg
        if bg:    self._bg    = bg
        if hover: self._hover = hover
        self._text = text
        self._draw(self._bg)

    def config(self, **kwargs):
        if "state" in kwargs:
            self._enabled = kwargs["state"] != tk.DISABLED

    def _click(self):
        if self._enabled and self._cmd:
            self._cmd()


# ── Hold-to-Exit Button ────────────────────────────────────────────────────────
class HoldExitBtn:
    """Requires a 3-second continuous hold to close the app."""
    HOLD_SECONDS = 3

    def __init__(self, parent, command, w=148, h=BTN_H, r=16,
                 parent_bg=TOOLBAR_BG, font=None):
        self._cmd      = command
        self._w        = w
        self._h        = h
        self._r        = r
        self._font     = font or tkfont.Font(family=BTN_FONT, size=14, weight="bold")
        self._after_id = None
        self._count    = 0
        self._holding  = False

        self.canvas = tk.Canvas(parent, width=w, height=h,
                                bg=parent_bg, highlightthickness=0, bd=0)
        self.canvas.bind("<Button-1>",        self._on_press)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.after(10, self._draw_idle)

    def pack(self, **kwargs):
        self.canvas.pack(**kwargs)

    def _draw(self, fill, text, fg="#e0e2e6"):
        self.canvas.delete("all")
        w, h, r = self._w, self._h, self._r
        for x, y, s in [(0, 0, 90), (w-2*r, 0, 0), (0, h-2*r, 180), (w-2*r, h-2*r, 270)]:
            self.canvas.create_arc(x, y, x+2*r, y+2*r,
                                   start=s, extent=90,
                                   fill=fill, outline=fill)
        self.canvas.create_rectangle(r, 0, w-r, h, fill=fill, outline=fill)
        self.canvas.create_rectangle(0, r, w, h-r, fill=fill, outline=fill)
        self.canvas.create_text(w//2, h//2, text=text, fill=fg,
                                font=self._font, anchor="center")

    def _draw_idle(self):
        self._draw("#3d4147", "Hold to Exit")

    def _on_press(self, event):
        self._holding  = True
        self._count    = self.HOLD_SECONDS
        self._tick()

    def _tick(self):
        if not self._holding:
            return
        if self._count <= 0:
            self._draw("#dc2626", "Exiting...", fg="#ffffff")
            self.canvas.after(300, self._cmd)
            return
        self._draw("#ea6c1e", f"Hold... {self._count}", fg="#ffffff")
        self._count   -= 1
        self._after_id = self.canvas.after(1000, self._tick)

    def _on_release(self, event):
        self._holding = False
        if self._after_id:
            self.canvas.after_cancel(self._after_id)
            self._after_id = None
        self._count = 0
        self._draw_idle()


class CaptionApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Live Captions")
        self.root.geometry(f"{WINDOW_W}x{WINDOW_H}")
        self.root.resizable(False, False)
        root.attributes("-fullscreen", True)
        self.root.configure(bg=BG)

        self.listening      = False
        self.font_idx       = DEFAULT_SIZE
        self._stop_event    = threading.Event()
        self.lines          = []
        self._arecord       = None
        self._last_text     = ""
        self._auto_stop_id  = None

        self._build_ui()
        self._set_status("Ready", STATUS_CLR)
        self.start_btn.config(state=tk.NORMAL)

    # ── UI ─────────────────────────────────────────────────────────────────────
    def _build_ui(self):
        toolbar = tk.Frame(self.root, bg=TOOLBAR_BG)
        toolbar.pack(fill=tk.X, side=tk.TOP)

        inner = tk.Frame(toolbar, bg=TOOLBAR_BG)
        inner.pack(fill=tk.X, padx=18, pady=10)

        btn_font    = tkfont.Font(family=BTN_FONT, size=15, weight="bold")
        sm_font     = tkfont.Font(family=BTN_FONT, size=14, weight="bold")
        title_font  = tkfont.Font(family=BTN_FONT, size=16)
        status_font = tkfont.Font(family=BTN_FONT, size=12)
        exit_font   = tkfont.Font(family=BTN_FONT, size=13, weight="bold")

        # Title
        title_frame = tk.Frame(inner, bg=TOOLBAR_BG)
        title_frame.pack(side=tk.LEFT, padx=(0, 20))
        tk.Label(title_frame, text="●", bg=TOOLBAR_BG, fg=BTN_BLUE,
                 font=title_font).pack(side=tk.LEFT, padx=(0, 6))
        tk.Label(title_frame, text="Live Captions", bg=TOOLBAR_BG, fg=TITLE_CLR,
                 font=title_font).pack(side=tk.LEFT)

        tk.Frame(inner, bg=DIVIDER, width=1, height=50).pack(
            side=tk.LEFT, padx=(0, 20))

        # Start — blue
        self.start_btn = RoundBtn(
            inner, "▶  Start", self._toggle_listening,
            w=180, h=BTN_H, r=16,
            bg=BTN_BLUE, hover=BTN_BLUE_HV, fg="#ffffff",
            parent_bg=TOOLBAR_BG, font=btn_font)
        self.start_btn.pack(side=tk.LEFT, padx=(0, 10))

        # Clear — grey
        RoundBtn(inner, "⌫  Clear", self._clear,
                 w=148, h=BTN_H, r=16,
                 bg=BTN_GREY, hover=BTN_GREY_HV, fg=BTN_GREY_FG,
                 parent_bg=TOOLBAR_BG, font=btn_font
                 ).pack(side=tk.LEFT, padx=(0, 10))

        # A− A+
        RoundBtn(inner, "A−", self._size_down,
                 w=74, h=BTN_H, r=16,
                 bg=BTN_GREY, hover=BTN_GREY_HV, fg=BTN_GREY_FG,
                 parent_bg=TOOLBAR_BG, font=sm_font
                 ).pack(side=tk.LEFT, padx=(0, 6))

        RoundBtn(inner, "A+", self._size_up,
                 w=74, h=BTN_H, r=16,
                 bg=BTN_GREY, hover=BTN_GREY_HV, fg=BTN_GREY_FG,
                 parent_bg=TOOLBAR_BG, font=sm_font
                 ).pack(side=tk.LEFT)

        # Hold-to-exit — right side
        HoldExitBtn(inner, self.on_close,
                    w=148, h=BTN_H, r=16,
                    parent_bg=TOOLBAR_BG, font=exit_font
                    ).pack(side=tk.RIGHT, padx=(10, 0))

        # Status — right side, inside exit button
        self.status_lbl = tk.Label(
            inner, text="● Ready", bg=TOOLBAR_BG, fg=STATUS_CLR,
            font=status_font)
        self.status_lbl.pack(side=tk.RIGHT, padx=(0, 16))

        # Accent divider
        tk.Frame(self.root, bg=ACCENT, height=2).pack(fill=tk.X)

        # Caption area
        self._update_font()
        self.text_widget = tk.Text(
            self.root,
            bg=BG, fg=TEXT_CURRENT,
            font=self.caption_font, wrap=tk.WORD,
            relief=tk.FLAT, bd=0, state=tk.DISABLED,
            cursor="arrow", spacing1=14, spacing3=14,
            padx=32, pady=22)
        self.text_widget.pack(fill=tk.BOTH, expand=True)
        self.text_widget.tag_configure("current", foreground=TEXT_CURRENT)
        self.text_widget.tag_configure("old",     foreground=TEXT_OLD)
        self.text_widget.bind("<Button-1>", lambda e: "break")

    # ── Font ───────────────────────────────────────────────────────────────────
    def _update_font(self):
        self.caption_font = tkfont.Font(
            family=CAPTION_FONT, size=FONT_SIZES[self.font_idx])

    def _apply_font(self):
        self._update_font()
        self.text_widget.configure(font=self.caption_font)
        self._redraw_text()

    def _size_up(self):
        if self.font_idx < len(FONT_SIZES) - 1:
            self.font_idx += 1
            self._apply_font()

    def _size_down(self):
        if self.font_idx > 0:
            self.font_idx -= 1
            self._apply_font()

    # ── Captions ───────────────────────────────────────────────────────────────
    def _append_line(self, text):
        self.lines.insert(0, text)
        if len(self.lines) > MAX_LINES:
            self.lines = self.lines[:MAX_LINES]
        self._redraw_text()

    def _redraw_text(self):
        self.text_widget.configure(state=tk.NORMAL)
        self.text_widget.delete("1.0", tk.END)
        for i, line in enumerate(self.lines):
            self.text_widget.insert(tk.END, line + "\n",
                                    "current" if i == 0 else "old")
        self.text_widget.configure(state=tk.DISABLED)

    def _clear(self):
        self.lines = []
        self._last_text = ""
        self._redraw_text()

    def _set_status(self, msg, color):
        self.status_lbl.configure(text=f"● {msg}", fg=color)

    # ── Listen ─────────────────────────────────────────────────────────────────
    def _toggle_listening(self):
        if self.listening:
            self._stop_listening()
        else:
            self._start_listening()

    def _start_listening(self):
        self.listening = True
        self._stop_event.clear()
        self.start_btn.set_text("■  Stop",
                                 fg="#ffffff",
                                 bg=BTN_ORANGE,
                                 hover=BTN_ORANGE_HV)
        self._set_status("Listening", START_CLR)
        self._auto_stop_id = self.root.after(600_000, self._auto_stop)
        threading.Thread(target=self._audio_loop, daemon=True).start()

    def _stop_listening(self):
        self.listening = False
        self._stop_event.set()
        if self._auto_stop_id:
            self.root.after_cancel(self._auto_stop_id)
            self._auto_stop_id = None
        if self._arecord and self._arecord.poll() is None:
            self._arecord.terminate()
        self.start_btn.set_text("▶  Start",
                                 fg="#ffffff",
                                 bg=BTN_BLUE,
                                 hover=BTN_BLUE_HV)
        self._set_status("Paused", STATUS_CLR)

    def _auto_stop(self):
        self._auto_stop_id = None
        self._stop_listening()
        self._set_status("Timed out", STATUS_CLR)

    # ── Audio loop ─────────────────────────────────────────────────────────────
    def _audio_loop(self):
        chunk_num = 0
        try:
            while not self._stop_event.is_set():
                self.root.after(0, lambda: self._set_status("Listening", START_CLR))
                wav_file = f"/tmp/caption_chunk_{chunk_num % 2}.wav"
                chunk_num += 1
                self._arecord = subprocess.Popen(
                    ["arecord", "-D", AUDIO_DEVICE, "-f", "S16_LE",
                     "-r", str(SAMPLE_RATE), "-c", str(CHANNELS),
                     "-d", str(CHUNK_SECONDS), "-q", wav_file],
                    stderr=subprocess.DEVNULL)
                self._arecord.wait()
                if self._stop_event.is_set():
                    break
                threading.Thread(target=self._transcribe_file,
                                 args=(wav_file, self._last_text),
                                 daemon=True).start()
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: self._stop_listening())
            self.root.after(0, lambda: self._append_line(f"[Error: {err}]"))

    # ── Transcription ──────────────────────────────────────────────────────────
    def _transcribe_file(self, wav_file, previous_text):
        try:
            with open(wav_file, "rb") as f:
                wav_data = f.read()

            pcm_data = wav_data[44:]
            if len(pcm_data) > 0:
                if audioop.rms(pcm_data, 2) < SILENCE_THRESHOLD:
                    if self.listening:
                        self.root.after(0, lambda: self._set_status("Listening", START_CLR))
                    return

            self.root.after(0, lambda: self._set_status("Transcribing…", ACCENT))
            wav_b64 = base64.b64encode(wav_data).decode("utf-8")

            context = (
                f'The previous caption ended with: "{previous_text}". '
                "If this audio continues that sentence, complete it naturally. "
                "If it is a new sentence, just transcribe it on its own. "
            ) if previous_text else ""

            prompt = (
                "Listen to this audio. "
                "If you hear clear human speech, transcribe only the spoken words. "
                f"{context}"
                "If there is silence, background noise, or no clear speech, "
                "respond with exactly the word EMPTY and nothing else. "
                "Do not include timestamps, numbers, labels, or commentary."
            )

            payload = json.dumps({"contents": [{"parts": [
                {"inline_data": {"mime_type": "audio/wav", "data": wav_b64}},
                {"text": prompt}
            ]}]}).encode("utf-8")

            url = ("https://generativelanguage.googleapis.com/v1beta/models/"
                   f"gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}")
            req = urllib.request.Request(url, data=payload,
                                         headers={"Content-Type": "application/json"},
                                         method="POST")

            with urllib.request.urlopen(req, timeout=15) as resp:
                result = json.loads(resp.read().decode("utf-8"))

            text = (result.get("candidates", [{}])[0]
                    .get("content", {}).get("parts", [{}])[0]
                    .get("text", "").strip())

            text = re.sub(r'\[?\d{1,2}:\d{2}(:\d{2})?\]?', '', text).strip()
            is_echo = any(w in text.lower() for w in PROMPT_WORDS)

            if text and text not in JUNK and len(text) > 2 and not is_echo:
                self._last_text = text
                self.root.after(0, lambda t=text: self._append_line(t))

        except urllib.error.HTTPError as e:
            code = e.code
            body = e.read().decode("utf-8")[:80]
            if code == 429:
                time.sleep(2)
            else:
                self.root.after(0, lambda: self._stop_listening())
                self.root.after(0, lambda: self._append_line(f"[API error {code}: {body}]"))
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: self._append_line(f"[Error: {err}]"))
        finally:
            if self.listening:
                self.root.after(0, lambda: self._set_status("Listening", START_CLR))

    # ── Shutdown ───────────────────────────────────────────────────────────────
    def on_close(self):
        self._stop_event.set()
        if self._arecord and self._arecord.poll() is None:
            self._arecord.terminate()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = CaptionApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
