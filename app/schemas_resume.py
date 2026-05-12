from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ResumeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    original_filename: str
    stored_filename: str
    file_path: str
    file_size: int
    mime_type: str
    parsing_status: str
    created_at: datetime
    updated_at: datetime | None


class ResumeUploadResponse(ResumeOut):
    pass


class ResumeTextOut(BaseModel):
    user_id: int
    parsing_status: str
    parsed_text: str | None


class ResumeParseResponse(BaseModel):
    ok: bool
    parsing_status: str
    extracted_text_length: int
