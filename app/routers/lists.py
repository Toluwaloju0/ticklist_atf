from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..access import find_list
from ..db import Item, TodoList, User
from ..security import get_db, require_user
from ..validate import clean_text

router = APIRouter()


class NameBody(BaseModel):
    name: str | None = None


class TextBody(BaseModel):
    text: str | None = None


def item_json(item: Item) -> dict:
    return {"id": item.id, "list_id": item.list_id, "text": item.text, "done": item.done}


@router.get("")
def all_lists(user: User = Depends(require_user), db: Session = Depends(get_db)):
    open_count = func.coalesce(func.sum(case((Item.done.is_(False), 1), else_=0)), 0)
    rows = db.execute(
        select(TodoList.id, TodoList.name, open_count)
        .outerjoin(Item, Item.list_id == TodoList.id)
        .where(TodoList.user_id == user.id).group_by(TodoList.id).order_by(TodoList.id)
    ).all()
    return [{"id": r[0], "name": r[1], "open_count": int(r[2])} for r in rows]


@router.post("", status_code=201)
def create_list(body: NameBody, user: User = Depends(require_user), db: Session = Depends(get_db)):
    todo = TodoList(user_id=user.id, name=clean_text(body.name, "List name", 100))
    db.add(todo)
    db.commit()
    return {"id": todo.id, "name": todo.name, "open_count": 0}


@router.patch("/{list_id}")
def rename_list(list_id: str, body: NameBody, user: User = Depends(require_user), db: Session = Depends(get_db)):
    todo = find_list(db, user, list_id)
    todo.name = clean_text(body.name, "List name", 100)
    db.commit()
    return {"id": todo.id, "name": todo.name}


@router.delete("/{list_id}", status_code=204)
def delete_list(list_id: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    db.delete(find_list(db, user, list_id))
    db.commit()
    return Response(status_code=204)


@router.get("/{list_id}/items")
def list_items(list_id: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    todo = find_list(db, user, list_id)
    items = db.scalars(select(Item).where(Item.list_id == todo.id).order_by(Item.done, Item.id)).all()
    return [item_json(i) for i in items]


@router.post("/{list_id}/items", status_code=201)
def add_item(list_id: str, body: TextBody, user: User = Depends(require_user), db: Session = Depends(get_db)):
    todo = find_list(db, user, list_id)
    item = Item(list_id=todo.id, text=clean_text(body.text, "Item", 500))
    db.add(item)
    db.commit()
    return item_json(item)
