from datetime import date

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, StrictBool
from sqlalchemy.orm import Session

from ..access import find_item
from ..db import User
from ..security import get_db, require_user
from ..validate import check_due_date, clean_text
from .lists import item_json

router = APIRouter()


class ItemPatch(BaseModel):
    text: str | None = None
    done: StrictBool | None = None
    due_date: date | None = None  # send null to clear it


@router.patch("/{item_id}")
def update_item(item_id: str, body: ItemPatch, user: User = Depends(require_user), db: Session = Depends(get_db)):
    item = find_item(db, user, item_id)
    if "text" in body.model_fields_set:
        item.text = clean_text(body.text, "Item", 500)
    if "done" in body.model_fields_set and body.done is not None:
        item.done = body.done
    if "due_date" in body.model_fields_set:
        item.due_date = check_due_date(body.due_date)
    db.commit()
    return item_json(item)


@router.delete("/{item_id}", status_code=204)
def delete_item(item_id: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    db.delete(find_item(db, user, item_id))
    db.commit()
    return Response(status_code=204)
