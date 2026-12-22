"""Every permission check lives here. List sharing (a stretch goal) would only
need to change these two queries."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Item, TodoList, User


def parse_id(value: str) -> int:
    if not value.isascii() or not value.isdigit() or not 1 <= int(value) <= 2147483647:
        raise HTTPException(404, "Not found.")
    return int(value)


def find_list(db: Session, user: User, list_id: str) -> TodoList:
    found = db.scalars(select(TodoList).where(TodoList.id == parse_id(list_id), TodoList.user_id == user.id)).first()
    if not found:  # 404 rather than 403, so other users' ids are not revealed
        raise HTTPException(404, "List not found.")
    return found


def find_item(db: Session, user: User, item_id: str) -> Item:
    found = db.scalars(
        select(Item).join(TodoList, TodoList.id == Item.list_id)
        .where(Item.id == parse_id(item_id), TodoList.user_id == user.id)
    ).first()
    if not found:
        raise HTTPException(404, "Item not found.")
    return found
