from app.core.logger import logger
from app.utils.whatsapp_sender_service import WhatsAppSender

class WhatsAppService:


    def __init__(self):
        self.sender = WhatsAppSender()

    def send_report(
        self,
        to_number: str,
        message: str,
        report_url: str | None = None,
    ):

        logger.info(
            f"Sending WhatsApp report to {to_number}"
        )

        if not message and not report_url:
            raise ValueError(
                "Either message or report_url is required"
            )

        result = self.sender.send_report(
            to_number=to_number,
            message_text=message,
            report_url=report_url,
        )

        return {
            "status": "success",
            "sid": result.get("sid"),
            "to": result.get("to"),
            "url": report_url,
        }

