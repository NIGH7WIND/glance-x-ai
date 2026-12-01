import logging
import os
import queue
import re
import threading
import time
from typing import Optional, Protocol, Tuple
import numpy as np
import sounddevice as sd

import config

logger = logging.getLogger("overlay_assistant.tts")


class BaseTTSBackend(Protocol):
    sample_rate: int

    def generate_audio(self, text: str) -> np.ndarray:
        ...


class PocketTTSBackend:
    """TTS backend using Pocket-TTS with cached voice state."""

    def __init__(self, voice_name: str = "alba"):
        logger.info("Initializing Pocket-TTS backend (voice=%s)...", voice_name)
        from pocket_tts import TTSModel, export_model_state

        self.tts_model = TTSModel.load_model()
        self.sample_rate = self.tts_model.sample_rate
        self.voice_name = voice_name

        state_file = f"{self.voice_name}_voice.safetensors"
        if os.path.exists(state_file):
            logger.info("Loading cached voice state from %s", state_file)
            self.voice_state = self.tts_model.get_state_for_audio_prompt(state_file)
        else:
            logger.info("Generating and exporting voice state for %s", voice_name)
            self.voice_state = self.tts_model.get_state_for_audio_prompt(self.voice_name)
            export_model_state(self.voice_state, state_file)

    def generate_audio(self, text: str) -> np.ndarray:
        clean_text = text.strip()
        if clean_text and clean_text[-1] not in ".!?,:;":
            clean_text += "."

        audio_tensor = self.tts_model.generate_audio(self.voice_state, clean_text)
        audio = audio_tensor.numpy()

        # Add 250ms of trailing silence so the period cadence lands naturally without clipping
        silence_len = int(self.sample_rate * 0.25)
        return np.pad(audio, (0, silence_len), mode="constant")


class KokoroTTSBackend:
    """TTS backend using ultra-fast Kokoro-82M ONNX runtime (~30-50ms latency, no PyTorch)."""

    def __init__(
        self,
        model_path: Optional[str] = None,
        voices_path: Optional[str] = None,
        voice: Optional[str] = None,
    ):
        model_path = model_path or getattr(config, "KOKORO_MODEL_PATH", "kokoro-v1.0.onnx")
        voices_path = voices_path or getattr(config, "KOKORO_VOICES_PATH", "voices-v1.0.bin")
        self.voice = voice or getattr(config, "KOKORO_VOICE", "af_sarah")

        logger.info(
            "Initializing Kokoro-ONNX backend (model=%s, voice=%s)...",
            model_path,
            self.voice,
        )

        try:
            from kokoro_onnx import Kokoro
        except ImportError as e:
            raise RuntimeError(
                "kokoro-onnx package is not installed. Install with `uv pip install kokoro-onnx soundfile`."
            ) from e

        if not os.path.exists(model_path) or not os.path.exists(voices_path):
            raise FileNotFoundError(
                f"Kokoro model files not found ({model_path}, {voices_path}). "
                "Download kokoro-v1.0.onnx and voices-v1.0.bin to enable Kokoro."
            )

        self.kokoro = Kokoro(model_path, voices_path)
        self.sample_rate = 24000

        # Warm up phonemizer and ONNX graph so the first user hotkey has 0ms load delay
        try:
            self.kokoro.create("warmup", voice=self.voice, speed=1.0, lang="en-us")
        except Exception:
            pass

    def generate_audio(self, text: str) -> np.ndarray:
        clean_text = text.strip()
        if clean_text and clean_text[-1] not in ".!?,:;":
            clean_text += "."

        samples, _ = self.kokoro.create(
            text=clean_text,
            voice=self.voice,
            speed=1.0,
            lang="en-us",
        )
        audio = np.asarray(samples, dtype=np.float32)

        # Add 250ms of natural silence padding at the end of each sentence
        # so the final consonant / period cadence settles naturally without clipping
        silence_len = int(self.sample_rate * 0.25)
        return np.pad(audio, (0, silence_len), mode="constant")


def create_tts_backend(voice_name: str = "alba") -> BaseTTSBackend:
    requested_engine = getattr(config, "TTS_ENGINE", "pocket").lower()

    if requested_engine == "kokoro":
        try:
            return KokoroTTSBackend()
        except Exception as e:
            logger.warning(
                "Failed to initialize Kokoro TTS backend (%s). Falling back to Pocket-TTS.",
                e,
            )

    return PocketTTSBackend(voice_name=voice_name)


class SpeechManager:
    """
    Pipelined Speech Manager:
    text_buffer -> gen_queue -> [gen_worker] -> audio_queue -> [play_worker]

    process_text_chunk() only does string splitting and queue.put() — non-blocking.
    Model inference runs on gen_worker, audio playback on play_worker.
    """

    MAX_LOOKAHEAD = 2
    LONG_SENTENCE_WORD_LIMIT = 30

    def __init__(self, voice_name: str = "alba"):
        self.voice_name = voice_name
        self.text_buffer = ""
        self.is_running = True

        self.gen_queue = queue.Queue()
        self.audio_queue = queue.Queue(maxsize=self.MAX_LOOKAHEAD)

        self._epoch = 0
        self._epoch_lock = threading.Lock()

        self.backend = create_tts_backend(voice_name=self.voice_name)
        self.sample_rate = self.backend.sample_rate

        self.gen_thread = threading.Thread(target=self._gen_worker, daemon=True)
        self.gen_thread.start()

        self.playback_thread = threading.Thread(target=self._play_worker, daemon=True)
        self.playback_thread.start()
        logger.info("SpeechManager initialized and worker threads started")

    def process_text_chunk(self, chunk: str):
        """Accumulate streaming tokens; enqueue complete sentences for generation."""
        self.text_buffer += chunk

        sentences = re.split(r'(?<=[.!?\n])\s+', self.text_buffer)
        if len(sentences) > 1:
            for sentence in sentences[:-1]:
                clean = sentence.strip()
                if clean:
                    self._enqueue_for_generation(clean)
            self.text_buffer = sentences[-1]

        self._maybe_cut_long_sentence()

    def _maybe_cut_long_sentence(self):
        """If sentence is unusually long without punctuation, cut at comma or word limit."""
        words = self.text_buffer.split()
        if len(words) < self.LONG_SENTENCE_WORD_LIMIT:
            return
        head = " ".join(words[: self.LONG_SENTENCE_WORD_LIMIT])
        comma_idx = self.text_buffer.find(",")
        if 0 < comma_idx <= len(head) + 20:
            head = self.text_buffer[: comma_idx + 1]
        clean = head.strip()
        if clean:
            self._enqueue_for_generation(clean)
            self.text_buffer = self.text_buffer[len(head):].lstrip()

    def finalize(self):
        """Flush remaining buffered text at stream completion."""
        clean = self.text_buffer.strip()
        if clean:
            self._enqueue_for_generation(clean)
        self.text_buffer = ""

    def _enqueue_for_generation(self, text: str):
        with self._epoch_lock:
            epoch = self._epoch
        self.gen_queue.put((epoch, text))

    def _gen_worker(self):
        while self.is_running:
            item = self.gen_queue.get()
            if item is None:
                break
            epoch, text = item

            with self._epoch_lock:
                current_epoch = self._epoch
            if epoch != current_epoch:
                continue

            try:
                t0 = time.perf_counter()
                audio_data = self.backend.generate_audio(text)
                gen_time_ms = (time.perf_counter() - t0) * 1000
                audio_dur_s = len(audio_data) / self.sample_rate
                rtf = audio_dur_s / (gen_time_ms / 1000) if gen_time_ms > 0 else 0
                logger.info(
                    "TTS generated %.2fs audio in %.0fms (%.2fx real-time) | '%s%s'",
                    audio_dur_s,
                    gen_time_ms,
                    rtf,
                    text[:35],
                    "..." if len(text) > 35 else "",
                )
            except Exception:
                logger.exception("TTS generation error for text: %s", text)
                continue

            with self._epoch_lock:
                current_epoch = self._epoch
            if epoch != current_epoch:
                continue

            while self.is_running:
                try:
                    self.audio_queue.put((epoch, audio_data), timeout=0.2)
                    break
                except queue.Full:
                    continue

    def _play_worker(self):
        while self.is_running:
            try:
                item = self.audio_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is None:
                break
            epoch, audio_data = item

            with self._epoch_lock:
                current_epoch = self._epoch
            if epoch != current_epoch:
                continue

            try:
                sd.play(audio_data, samplerate=self.sample_rate)
                sd.wait()
            except Exception:
                # Catch playback interruptions (e.g. sd.stop() called by user cancel)
                pass

    def stop(self):
        """Interrupt speech immediately and clear in-flight queues."""
        with self._epoch_lock:
            self._epoch += 1

        try:
            sd.stop()
        except Exception:
            pass

        for q in (self.gen_queue, self.audio_queue):
            with q.mutex:
                q.queue.clear()

        self.text_buffer = ""

    def shutdown(self):
        """Fully stop worker threads."""
        self.is_running = False
        self.stop()
        self.gen_queue.put(None)
        try:
            self.audio_queue.put_nowait(None)
        except queue.Full:
            with self.audio_queue.mutex:
                self.audio_queue.queue.clear()
            self.audio_queue.put_nowait(None)
