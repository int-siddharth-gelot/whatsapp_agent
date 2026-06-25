"""
app/helper/phone_utils.py

Phone number normalisation — single source of truth.
"whatsapp:+918238253101"  →  "8238253101"
"""


def normalize_phone(phone: str) -> str:
    """Returns the 10-digit local number used as the DB / session key."""
    clean = phone.replace("whatsapp:", "").strip().lstrip("+")
    if len(clean) > 10:
        clean = clean[-10:]
    return clean


def to_twilio_number(clean_phone: str) -> str:
    """Returns full Twilio WhatsApp address: whatsapp:+91XXXXXXXXXX"""
    return f"whatsapp:+91{clean_phone}"
