import os
from datetime import datetime
from weasyprint import HTML

from app.core.logger import logger

class PDFGenerator:
    def html_to_pdf(self, html_content: str, output_path: str) -> str:
        try:
            if not html_content:
                raise ValueError("Empty HTML content")
            directory = os.path.dirname(output_path)
            if directory and not os.path.exists(directory):
                os.makedirs(directory, exist_ok=True)
            logger.info(f"Generating PDF at: {output_path}")
            HTML(string=html_content).write_pdf(output_path)
            logger.info(f"PDF generated successfully: {output_path}")
            return output_path

        except Exception as e:
            logger.exception("PDF generation failed")
            raise RuntimeError(f"PDF generation failed: {str(e)}")

    @staticmethod
    def generate_filename(prefix: str = "solar_report") -> str:
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        return f"{prefix}_{timestamp}.pdf"