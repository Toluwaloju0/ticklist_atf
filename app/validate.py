from fastapi import HTTPException


def clean_text(value: str | None, label: str, max_len: int) -> str:
    text = (value or "").replace("\0", "").strip()
    if not text:
        raise HTTPException(400, f"{label} cannot be empty.")
    if len(text) > max_len:
        raise HTTPException(400, f"{label} must be {max_len} characters or fewer.")
    return text


def check_due_date(value):
    """Due dates are optional; reject obviously wrong years."""
    if value is not None and not 1970 <= value.year <= 2100:
        raise HTTPException(400, "Pick a due date between 1970 and 2100.")
    return value
