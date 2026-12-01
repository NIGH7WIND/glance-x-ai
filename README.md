# GlanceXAi

**A screen-anywhere AI overlay assistant.** Press a global hotkey, drag a box around anything on your screen, and GlanceXAi analyzes it in context, streams a focused answer right where you're working, and speaks it aloud.

https://github.com/user-attachments/assets/cc4d1b6e-24f9-4f91-affe-0a107e2188f8

---

## Features

- 🔥 **Instant AI summaries** — drag-select any screen region for a context-aware answer
- ⚡ **Low-latency capture & streaming** — non-blocking async screen capture with fast JPEG encoding (`quality=85`) and persistent HTTP connection pooling
- 🖼️ **Full-screen context** — the model sees both your high-res crop and a downscaled full screenshot to infer what you're doing
- 🌍 **Agentic web search** — autonomous Tavily-powered search with a live visual status badge (`🔍 Searching: ...`) in the popup
- 🗣️ **Modular streaming TTS** — real-time sentence-pipelined speech synthesis supporting **Kokoro-ONNX** (fast, natural) with automatic **Pocket-TTS** fallback and natural inter-sentence cadence padding
- ⌨️ **Global hotkeys** — trigger and dismiss from anywhere, no window focus needed

---

## How It Works

1. **Trigger** — Press `Ctrl+Alt+Shift` anywhere to open a fullscreen selection overlay.
2. **Select** — Drag a box around anything on screen (an error, a price, a chart, a form field…).
3. **Capture** — GlanceXAi asynchronously captures the full screenshot and your crop, downscaling and JPEG-encoding them off the UI thread.
4. **Analyze** — A local vision-language model (`llama.cpp`) processes both images, autonomously running Tavily web searches if needed while showing a status indicator.
5. **Stream** — The answer streams live token-by-token into a "Spotlight" popup next to your selection while sentences are synthesized and spoken aloud concurrently.
6. **Follow-up** — Continue the conversation directly in the popup input box.

---

## Architecture

```
hotkey.py ──▶ ui/drag_overlay ──▶ capture.py (async thread, JPEG)
                                       │
                                       ▼
                                    main.py ──▶ api_client.py ──▶ llama.cpp (OpenAI API)
                                       │              │
                                       │              ▼
                                       │        web_search.py (Tavily, optional)
                                       │
                    ┌──────────────────┴──────────────────┐
                    ▼                                     ▼
              ui/spotlight                           tts_engine.py
         (throttled text + status)            (Kokoro-ONNX / Pocket-TTS)
```

| File | Responsibility |
|---|---|
| `main.py` | App bootstrap, Qt + `qasync` event loop, hotkey wiring, async orchestration |
| `capture.py` | Multi-monitor screen capture (`mss`), bilinear downscaling, JPEG base64 encoding |
| `api_client.py` | Persistent `AsyncOpenAI` streaming client with multi-turn tool-calling loop |
| `web_search.py` | Shared `AsyncTavilyClient` web search integration |
| `hotkey.py` | Global hotkey listener (`pynput`) |
| `ui/` | PyQt6 widgets — `drag_overlay.py` (selection), `spotlight.py` (throttled streaming popup & status badge) |
| `tts_engine.py` | Multi-threaded pipelined TTS (`KokoroTTSBackend` / `PocketTTSBackend`) with sentence cadence padding |
| `config.py` | Central configuration (hotkeys, model, image quality/dims, TTS backend, prompts) |
| `logging_setup.py` | Structured console & rotating file logging |
| `pyproject.toml` | Project metadata and `uv` dependency specification |

---

## Prerequisites

- Python 3.11+
- [`uv`](https://docs.astral.sh/uv/) (recommended) or `pip`
- A running `llama.cpp` server exposing an OpenAI-compatible `/v1/chat/completions` endpoint with a vision-capable model (e.g., `gemma-4-e4b-it`)
- *(Recommended for Kokoro TTS)* `kokoro-v1.0.onnx` and `voices-v1.0.bin` model files
- *(Optional)* A Tavily API key for autonomous web search

---

## Installation

### Using `uv` (Recommended)

```bash
# Clone
git clone https://github.com/NIGH7WIND/glancexai.git
cd glancexai

# Sync dependencies (include kokoro extra for fast ONNX TTS)
uv sync --extra kokoro
```

### Using `pip`

```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

pip install -r requirements.txt
# Optional for Kokoro TTS:
pip install kokoro-onnx soundfile
```

### Configuration (`.env`)

Create a `.env` file in the project root to configure web search and TTS:

```env
# Optional: enable autonomous web search
TAVILY_API_KEY=your_key_here

# TTS Engine: "kokoro" (fast ONNX, recommended) or "pocket" (fallback)
TTS_ENGINE=kokoro
KOKORO_MODEL_PATH=path/to/kokoro-v1.0.onnx
KOKORO_VOICES_PATH=path/to/voices-v1.0.bin
KOKORO_VOICE=af_sarah
```

> GlanceXAi expects the `llama.cpp` server at `http://localhost:8080/v1/chat/completions` by default. You can customize this and image dimensions in `config.py`.

---

## Usage

```bash
# With uv:
uv run python main.py

# Or with activated venv:
python main.py
```

1. Press `Ctrl+Alt+Shift` to open the selection overlay.
2. Drag a box around what you want analyzed.
3. The Spotlight popup streams the answer next to your selection (and shows `🔍 Searching: ...` during web lookups).
4. Type a follow-up in the popup and press `Enter` to continue the conversation.
5. Press `Escape` to dismiss the popup and stop audio playback, or `Ctrl+Alt+-` to exit the app.

---

<p align="center">Made with ❤️ — select anything, understand everything.</p>
