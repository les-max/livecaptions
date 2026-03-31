# LiveCaptions Pi

A fullscreen live captioning app for Raspberry Pi with a touchscreen. Listens through a USB mic, transcribes speech in real time using the Google Gemini API, and displays rolling captions on screen.

Built for accessibility — designed for a hard of hearing person to be able to have better spoken word conversations with another individual or small group.

---

## Hardware

- Raspberry Pi (tested on Pi 4)
- 1024x600 touchscreen
- USB microphone

---

## Requirements

**Python packages** (all standard library except system packages):

```bash
sudo apt install python3-tk fonts-open-sans
```

**Google Gemini API key** — get one free at [aistudio.google.com](https://aistudio.google.com)

---

## Setup

1. Clone the repo onto your Pi:

```bash
git clone https://github.com/les-max/livecaptions.git
cd livecaptions
```

2. Add your API key:

```bash
cp .env.example .env
nano .env
```

Paste your Gemini API key after `GEMINI_API_KEY=`

3. Run the app:

```bash
python3 captions_gui_fullscreen.py
```

---

## Auto-start on Boot

To launch the app automatically when the Pi boots, add this to your LXDE autostart file (`~/.config/lxsession/LXDE-pi/autostart`):

```
@bash /path/to/livecaptions/start.sh
```

Create `start.sh` in the repo folder:

```bash
#!/bin/bash
sleep 2
python3 /path/to/livecaptions/captions_gui_fullscreen.py
```

---

## How It Works

- Records audio in 4-second chunks using `arecord`
- Skips silent chunks automatically (no API call, no cost)
- Sends audio to Gemini 2.5 Flash for transcription
- Displays captions fullscreen — newest line at top, older lines dimmed
- Auto-stops after 10 minutes to prevent all-day background capture
- Hold-to-Exit button (3-second hold) returns to the desktop

---

## Configuration

Edit the constants at the top of `captions_gui_fullscreen.py`:

| Variable | Default | Description |
|----------|---------|-------------|
| `CHUNK_SECONDS` | 4 | Length of each audio chunk |
| `SAMPLE_RATE` | 48000 | Mic sample rate |
| `SILENCE_THRESHOLD` | 300 | RMS below this skips transcription |
| `FONT_SIZES` | [24,32,42,54] | Available caption sizes (A−/A+ buttons) |

---

## License

MIT
