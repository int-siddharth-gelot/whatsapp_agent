from datetime import date, datetime

from pydantic import BaseModel, field_validator, model_validator


class CustomReportRequest(BaseModel):
    phone: str
    start_date: str
    end_date: str

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def parse_date(cls, value: str) -> str:
        for fmt in ("%d-%m-%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(value.strip(), fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        raise ValueError(f"Invalid date '{value}'")

    @model_validator(mode="after")
    def validate_range(self):
        start = date.fromisoformat(self.start_date)
        end   = date.fromisoformat(self.end_date)
        if start > end:
            raise ValueError("start_date must be before end_date")
        return self