import os
import tempfile
import requests
from faster_whisper import WhisperModel

from app.core.logger import logger

class SpeechToTextService:

    def __init__(self):
        logger.info("Loading Faster-Whisper model...")

        self.model = WhisperModel(
            model_size_or_path="small",
            device="cpu",
            compute_type="int8"
        )

        logger.info("Faster-Whisper model loaded successfully")

    def download_audio(
        self,
        media_url: str,
        twilio_sid: str,
        twilio_token: str
    ) -> str:

        logger.info(f"Downloading audio from Twilio: {media_url}")

        response = requests.get(
            media_url,
            auth=(twilio_sid, twilio_token),
            timeout=30,
            allow_redirects=True
        )

        response.raise_for_status()

        temp_file = tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".ogg"
        )

        temp_file.write(response.content)
        temp_file.close()

        logger.info(
            f"Audio saved: {temp_file.name} "
            f"Size={len(response.content)} bytes"
        )

        return temp_file.name

    def _normalize_command(self, text: str) -> str:
        normalized = text.lower().strip()

        # Greeting
        greeting_words = [
            "hello",
            "hi",
            "hey",
            "helo",
            "हेलो",
            "नमस्ते",
            "હેલો",
            "નમસ્તે"
        ]

        if any(word in normalized for word in greeting_words):
            return "hello"

        # Report
        report_words = [
            "report",
            "रिपोर्ट",
            "રિપોર્ટ"
        ]

        if any(word in normalized for word in report_words):
            return "report"

        # Ticket
        ticket_words = [
            "ticket",
            "टिकट",
            "ટિકિટ"
        ]

        if any(word in normalized for word in ticket_words):
            return "ticket"

        # Support
        support_words = [
            "support",
            "सपोर्ट",
            "સપોર્ટ"
        ]

        if any(word in normalized for word in support_words):
            return "support"

        # Plant Status
        if (
            ("plant" in normalized and "status" in normalized)
            or
            ("प्लांट" in normalized and "स्टेटस" in normalized)
            or
            ("પ્લાન્ટ" in normalized and "સ્ટેટસ" in normalized)
        ):
            return "plant status"

        return text

    def transcribe(self, audio_path: str) -> str:
        try:
            logger.info(f"Starting transcription: {audio_path}")

            segments, info = self.model.transcribe(
                audio_path,
                beam_size=5,
                best_of=5,
                vad_filter=True,
                condition_on_previous_text=False,
                word_timestamps=False
            )

            text_parts = []

            for segment in segments:
                text_parts.append(segment.text)

            final_text = " ".join(text_parts).strip()

            logger.info(
                f"Transcription completed | "
                f"Language={info.language} | "
                f"Probability={getattr(info, 'language_probability', 'N/A')} | "
                f"Text={final_text}"
            )

            if not final_text:
                return ""

            return self._normalize_command(final_text)

        except Exception:
            logger.exception("Transcription failed")
            raise

        finally:
            if os.path.exists(audio_path):
                os.remove(audio_path)
                logger.info(f"Deleted temp file: {audio_path}")

    def transcribe_from_twilio(
        self,
        media_url: str,
        twilio_sid: str,
        twilio_token: str
    ) -> str:

        audio_path = self.download_audio(
            media_url,
            twilio_sid,
            twilio_token
        )

        return self.transcribe(audio_path)