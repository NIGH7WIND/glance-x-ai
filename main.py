import asyncio
import logging
import sys

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QRect, QObject, pyqtSignal
import qasync

from logging_setup import setup_logging

setup_logging()

import config
from hotkey import HotkeyListener
from capture import capture_full_and_crop
from api_client import Conversation, stream_reply, close_openai_client
from ui.drag_overlay import DragOverlay
from ui.spotlight import Spotlight
from tts_engine import SpeechManager

logger = logging.getLogger("overlay_assistant")


class _HotkeyBridge(QObject):
    """pynput fires on its own thread; re-emit on the Qt thread via signal."""
    triggered = pyqtSignal()


class App:
    def __init__(self):
        logger.info("App init: starting Qt + qasync event loop")
        self.qt_app = QApplication(sys.argv)
        self.loop = qasync.QEventLoop(self.qt_app)
        asyncio.set_event_loop(self.loop)

        # Initialize TTS Engine
        logger.info("Initializing TTS engine")
        self.tts = SpeechManager(voice_name="alba")

        self.drag_overlay = DragOverlay()
        self.spotlight = Spotlight()
        self.conversation: Conversation | None = None
        self._pending_query: str | None = None
        self._streaming = False

        self.drag_overlay.selection_made.connect(self._on_selection_made)
        self.spotlight.query_submitted.connect(self._on_query_submitted)
        self.spotlight.dismissed.connect(self._cancel_active_task)

        # Hotkey(s)
        self._bridge = _HotkeyBridge()
        self._bridge.triggered.connect(self._show_drag_overlay)
        self.hotkey = HotkeyListener(self._bridge.triggered.emit, config.HOTKEY)

        self._exit_bridge = _HotkeyBridge()
        self._exit_bridge.triggered.connect(self.shutdown)
        self.exit_hotkey = HotkeyListener(
            self._exit_bridge.triggered.emit, config.EXIT_HOTKEY
        )

        self._active_task: asyncio.Task | None = None
        self._shutting_down = False

    def _handle_stream_token(self, token: str):
        """Pass incoming streaming tokens to both the UI popup and TTS engine."""
        self.spotlight.append_summary_token(token)
        self.tts.process_text_chunk(token)

    def _cancel_active_task(self):
        if self._active_task is not None and not self._active_task.done():
            logger.info("Cancelling active task")
            self._active_task.cancel()
        self._active_task = None
        self._streaming = False
        # Stop speech playback immediately when tasks are dismissed or cancelled
        self.tts.stop()

    def shutdown(self):
        """Graceful exit hotkey."""
        if self._shutting_down:
            return
        self._shutting_down = True

        logger.info("Shutdown initiated (exit hotkey pressed)")
        self.loop.create_task(self._shutdown_async())

    async def _shutdown_async(self):
        # Stop TTS worker threads (generation + playback) and playback queue
        self.tts.shutdown()

        # Stop any in-flight asyncio work
        task = self._active_task
        self._cancel_active_task()

        # Close shared OpenAI client connection pool
        await close_openai_client()

        # Hide any overlays (Qt widgets)
        try:
            self.drag_overlay.hide()
        except Exception:
            logger.exception("Failed hiding drag_overlay")
        try:
            self.spotlight.hide()
        except Exception:
            logger.exception("Failed hiding spotlight")

        # Stop hotkey listeners (pynput threads)
        try:
            self.hotkey.stop()
        except Exception:
            logger.exception("Failed stopping hotkey listener")
        try:
            self.exit_hotkey.stop()
        except Exception:
            logger.exception("Failed stopping exit hotkey listener")

        # Let the active streaming task cancellation/cleanup finish.
        try:
            if task is not None:
                await asyncio.shield(task)
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("Error while awaiting cancelled streaming task")

        # Quit the Qt app
        try:
            self.qt_app.quit()
        except Exception:
            logger.exception("Failed calling qt_app.quit()")

    def _show_drag_overlay(self):
        logger.info("Hotkey received: showing drag overlay")
        virtual_geometry = self.qt_app.primaryScreen().virtualGeometry()
        self.drag_overlay.show_fullscreen_all_monitors(virtual_geometry)

    def _on_selection_made(self, rect: QRect):
        self._cancel_active_task()
        screen = self.qt_app.screenAt(rect.center())
        dpr = screen.devicePixelRatio()
        bbox = (
            int(rect.left() * dpr),
            int(rect.top() * dpr),
            int(rect.right() * dpr),
            int(rect.bottom() * dpr),
        )
        logger.info("Selection made: bbox=%s (dpr=%s)", bbox, dpr)

        screen_geo = screen.availableGeometry()
        self.spotlight.open_at(rect.left(), rect.bottom() + 8, screen_geo)
        self.conversation = None  # fresh session
        self._active_task = self.loop.create_task(self._run_summary(bbox))

    async def _run_summary(self, bbox):
        try:
            logger.info("Running summary capture+stream")
            full_b64, crop_b64 = await asyncio.to_thread(capture_full_and_crop, bbox)
            self.conversation = Conversation(full_b64, crop_b64)

            self._streaming = True
            await stream_reply(
                self.conversation,
                self._handle_stream_token,
                status_callback=self.spotlight.show_status,
            )
            self.tts.finalize()  # Flush remaining sentence buffer
            self._streaming = False
            logger.info("Summary stream finished")

            if self._pending_query:
                q = self._pending_query
                self._pending_query = None
                logger.info("Processing queued follow-up after summary")
                await self._run_followup(q)
        except asyncio.CancelledError:
            logger.info("Summary task cancelled")
            self._streaming = False
            self.tts.stop()
            raise
        except Exception as e:
            self._streaming = False
            self.tts.stop()
            logger.exception("Summary failed")
            self.spotlight.show_error(str(e))

    def _on_query_submitted(self, text: str):
        if self.conversation is None:
            logger.warning("Query submitted but no active conversation")
            return
        if self._streaming:
            logger.info("Streaming active: queueing follow-up (len=%s)", len(text))
            self._pending_query = text
            return
        logger.info("Query submitted: starting follow-up (len=%s)", len(text))
        self.loop.create_task(self._run_followup(text))

    async def _run_followup(self, text: str):
        try:
            self.conversation.add_user_text(text)
            self.spotlight.summary_label.setText(
                self.spotlight.summary_label.text() + "\n\n"
            )
            self._streaming = True
            logger.info("Follow-up stream started (len=%s)", len(text))
            await stream_reply(
                self.conversation,
                self._handle_stream_token,
                status_callback=self.spotlight.show_status,
            )
            self.tts.finalize()  # Flush remaining sentence buffer
            self._streaming = False
            logger.info("Follow-up stream finished")
        except asyncio.CancelledError:
            logger.info("Follow-up task cancelled")
            self._streaming = False
            self.tts.stop()
            raise
        except Exception:
            self._streaming = False
            self.tts.stop()
            logger.exception("Follow-up failed")

    def run(self):
        logger.info("App run: starting hotkey listeners")
        self.hotkey.start()
        self.exit_hotkey.start()
        with self.loop:
            self.loop.run_forever()


if __name__ == "__main__":
    logger.info("Starting overlay_assistant")
    app = App()
    app.run()