from twilio.rest import Client
import os

from app.core.logger import logger


class WhatsAppSender:

    def __init__(self):
        self.client = Client(
            os.getenv("TWILIO_ACCOUNT_SID"),
            os.getenv("TWILIO_AUTH_TOKEN"),
        )

        self.from_whatsapp = os.getenv(
            "TWILIO_WHATSAPP_FROM",
            "whatsapp:+14155238886"
        )

    # Twilio concatenated-body limit is 1600 chars; keep a small buffer.
    MAX_CHUNK = 1500

    def send_report(
        self,
        to_number: str,
        message_text: str,
        report_url: str | None = None,
    ):

        try:

            whatsapp_to = self._format_number(to_number)
            chunks = self._split_message(message_text)

            sids: list[str] = []
            for idx, chunk in enumerate(chunks):
                payload = {
                    "from_": self.from_whatsapp,
                    "to": whatsapp_to,
                    "body": chunk,
                }

                # Attach media only to the first chunk
                if report_url and idx == 0:
                    payload["media_url"] = [report_url]

                msg = self.client.messages.create(**payload)
                sids.append(msg.sid)
                logger.info(
                    "WhatsApp chunk %d/%d sent sid=%s (len=%d)",
                    idx + 1, len(chunks), msg.sid, len(chunk),
                )

            return {
                "status": "success",
                "sid": sids[0],
                "sids": sids,
                "to": whatsapp_to,
            }

        except Exception as e:
            logger.exception(f"WhatsApp send failed: {e}")
            raise

    # ------------------------------------------------------------------ #
    #  Message splitting helpers                                          #
    # ------------------------------------------------------------------ #

    def _split_message(self, text: str) -> list[str]:
        """Split *text* into ≤ MAX_CHUNK-sized parts on clean boundaries."""
        if len(text) <= self.MAX_CHUNK:
            return [text]

        chunks: list[str] = []
        remaining = text

        while remaining:
            if len(remaining) <= self.MAX_CHUNK:
                chunks.append(remaining)
                break

            # Try splitting at a paragraph break (\n\n)
            cut = remaining.rfind("\n\n", 0, self.MAX_CHUNK)
            if cut > 0:
                chunks.append(remaining[:cut].rstrip())
                remaining = remaining[cut:].lstrip("\n")
                continue

            # Fall back to a single newline
            cut = remaining.rfind("\n", 0, self.MAX_CHUNK)
            if cut > 0:
                chunks.append(remaining[:cut].rstrip())
                remaining = remaining[cut:].lstrip("\n")
                continue

            # Fall back to a sentence end (. ! ?)
            for sep in (". ", "! ", "? "):
                cut = remaining.rfind(sep, 0, self.MAX_CHUNK)
                if cut > 0:
                    cut += 1  # include the punctuation
                    break
            if cut > 0:
                chunks.append(remaining[:cut].rstrip())
                remaining = remaining[cut:].lstrip()
                continue

            # Last resort: hard cut at a space
            cut = remaining.rfind(" ", 0, self.MAX_CHUNK)
            if cut > 0:
                chunks.append(remaining[:cut])
                remaining = remaining[cut:].lstrip()
                continue

            # No good break point — hard cut
            chunks.append(remaining[: self.MAX_CHUNK])
            remaining = remaining[self.MAX_CHUNK :]

        return chunks

    def _format_number(self, number: str) -> str:
        return (
            number
            if number.startswith("whatsapp:")
            else f"whatsapp:{number}"
        )