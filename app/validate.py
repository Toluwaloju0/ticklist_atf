from fastapi import HTTPException


def clean_text(value: str | None, label: str, max_len: int) -> str:
    text = (value or "").replace("\0", "").strip()
    if not text:
        raise HTTPException(400, f"{label} cannot be empty.")
    if len(text) > max_len:
        raise HTTPException(400, f"{label} must be {max_len} characters or fewer.")
    return text
