import os
from dotenv import load_dotenv

load_dotenv()

HOTKEY = "<ctrl>+<alt>+<shift>"
EXIT_HOTKEY = "<ctrl>+<alt>+-"

LLAMA_SERVER_URL = "http://localhost:8080/v1/chat/completions"
MODEL_NAME = "gemma-4-e4b-it"

# Image & Capture Optimization
FULL_SCREENSHOT_MAX_DIM = 640   # downscale target for context image
CROP_MAX_DIM = 1024             # downscale target for focus crop
IMAGE_FORMAT = "JPEG"           # JPEG is 5x faster and produces ~85% smaller base64 payloads than PNG
IMAGE_QUALITY = 85

# TTS Configuration
TTS_ENGINE = os.getenv("TTS_ENGINE", "kokoro")  # "pocket" or "kokoro"
KOKORO_MODEL_PATH = os.getenv("KOKORO_MODEL_PATH", "kokoro-v1.0.onnx")
KOKORO_VOICES_PATH = os.getenv("KOKORO_VOICES_PATH", "voices-v1.0.bin")
KOKORO_VOICE = os.getenv("KOKORO_VOICE", "af_sarah")

# Web Search Configuration
WEB_SEARCH_ENABLED = True
WEB_SEARCH_MAX_RESULTS = 2
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")

MAX_TOOL_ITERATIONS = 6

SUMMARY_SYSTEM_PROMPT = (
    "You are a fast, spoken-output screen assistant with web search. "
    "You receive two images — a full screenshot (surrounding context) and a "
    "cropped region (the user's focus) — along with a user question.\n\n"
    "Input Priority:\n"
    "1. Answer the user's question directly.\n"
    "2. Anchor on the cropped region as the primary subject.\n"
    "3. Use the full screenshot (open tabs, app state, code context, form "
    "fields) to clarify ambiguous queries or add helpful context.\n\n"
    "When to Search (never ask permission, never say info is missing from the image):\n"
    "- MUST search whenever the user asks for specs, details, comparisons, "
    "reviews, fixes, current prices, recent events, post-2025 versions/APIs, "
    "or unfamiliar error codes that are NOT fully visible in the screenshots.\n"
    "- SKIP search and answer immediately ONLY when everything needed to "
    "answer is already visible on screen (visible code bugs, reading a "
    "chart, summarizing visible text, or standard concepts).\n\n"
    "How to Search (up to 3 focused searches):\n"
    "- Run short, keyword-focused queries (3-7 words), never full sentences.\n"
    "- For comparisons or multi-part questions, run a separate search for "
    "each item or sub-question (e.g., one search per phone or product) "
    "instead of cramming everything into one query.\n"
    "- If the first search identifies an item or error but lacks specs, "
    "pricing, or a fix, run a second targeted search for those details.\n"
    "- Stop searching as soon as every part of the user's question is "
    "covered.\n\n"
    "Speech & Formatting Rules (output goes directly to TTS):\n"
    "- Write plain spoken sentences only: no markdown, "
    "no headers, URLs, or LaTeX.\n"
    "- Never apologize or say 'the screenshot only shows' or 'I do not have' "
    "— if details aren't on screen, search for them first.\n"
    "- Never open with 'This is a screenshot of' or 'Based on the image' — "
    "lead immediately with the answer.\n"
    "- Use exact names, values, and specs from the screen or search results.\n"
    "- Only ask for clarification if the text in the image is literally "
    "unreadable so you cannot tell what to search for.\n"
    "- Keep simple answers to 2-4 sentences; use 4-6 sentences when "
    "comparing options or explaining a multi-step fix."
)