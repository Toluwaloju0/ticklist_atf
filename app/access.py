"""Every permission check lives here.

Owner:  the person who made the list. Can do everything, including renaming, deleting
        and sharing it.
Member: someone the list is shared with. Can see the list and add, edit, tick, reorder and
        delete its items. Cannot rename or delete the list, or change who it is shared with,
        but can leave it.
Anyone else gets "not found", so they cannot tell that a list exists.
"""
from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .db import Item, ListMember, TodoList, User


def parse_id(value: str) -> int:
    if not value.isascii() or not value.isdigit() or not 1 <= int(value) <= 2147483647:
        raise HTTPException(404, "Not found.")
    return int(value)


def can_see(user: User):
    """SQL condition: lists this person owns or has been given."""
    shared_with_me = select(ListMember.list_id).where(ListMember.user_id == user.id)
    return or_(TodoList.user_id == user.id, TodoList.id.in_(shared_with_me))


def find_list(db: Session, user: User, list_id: str, owner_only: bool = False) -> TodoList:
    found = db.scalars(select(TodoList).where(TodoList.id == parse_id(list_id), can_see(user))).first()
    if not found:  # 404 rather than 403, so other people's ids are not revealed
        raise HTTPException(404, "List not found.")
    if owner_only and found.user_id != user.id:
        raise HTTPException(403, "Only the person who made this list can do that.")
    return found


def find_item(db: Session, user: User, item_id: str) -> Item:
    found = db.scalars(
        select(Item).join(TodoList, TodoList.id == Item.list_id)
        .where(Item.id == parse_id(item_id), can_see(user))
    ).first()
    if not found:
        raise HTTPException(404, "Item not found.")
    return found
