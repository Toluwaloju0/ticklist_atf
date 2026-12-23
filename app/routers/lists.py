from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import case, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..access import can_see, find_list, parse_id
from ..db import Item, ListMember, TodoList, User
from ..security import get_db, require_user
from ..validate import check_due_date, clean_text

router = APIRouter()


class NameBody(BaseModel):
    name: str | None = None


class NewItem(BaseModel):
    text: str | None = None
    due_date: date | None = None


class ShareBody(BaseModel):
    identifier: str | None = None


class OrderBody(BaseModel):
    ids: list[int] = Field(max_length=2000)


def item_json(item: Item) -> dict:
    return {"id": item.id, "list_id": item.list_id, "text": item.text, "done": item.done,
            "due_date": item.due_date.isoformat() if item.due_date else None, "position": item.position}


@router.get("")
def all_lists(user: User = Depends(require_user), db: Session = Depends(get_db)):
    """Lists the person owns and lists shared with them."""
    rows = db.execute(
        select(TodoList, User.identifier).join(User, User.id == TodoList.user_id)
        .where(can_see(user)).order_by(TodoList.id)
    ).all()
    ids = [todo.id for todo, _ in rows]
    open_items = dict(db.execute(
        select(Item.list_id, func.sum(case((Item.done.is_(False), 1), else_=0)))
        .where(Item.list_id.in_(ids)).group_by(Item.list_id)
    ).all())
    members = dict(db.execute(
        select(ListMember.list_id, func.count()).where(ListMember.list_id.in_(ids)).group_by(ListMember.list_id)
    ).all())
    return [{"id": todo.id, "name": todo.name, "open_count": int(open_items.get(todo.id) or 0),
             "role": "owner" if todo.user_id == user.id else "member",
             "owner": owner, "member_count": int(members.get(todo.id) or 0)}
            for todo, owner in rows]


@router.post("", status_code=201)
def create_list(body: NameBody, user: User = Depends(require_user), db: Session = Depends(get_db)):
    todo = TodoList(user_id=user.id, name=clean_text(body.name, "List name", 100))
    db.add(todo)
    db.commit()
    return {"id": todo.id, "name": todo.name, "open_count": 0, "role": "owner",
            "owner": user.identifier, "member_count": 0}


@router.patch("/{list_id}")
def rename_list(list_id: str, body: NameBody, user: User = Depends(require_user), db: Session = Depends(get_db)):
    todo = find_list(db, user, list_id, owner_only=True)
    todo.name = clean_text(body.name, "List name", 100)
    db.commit()
    return {"id": todo.id, "name": todo.name}


@router.delete("/{list_id}", status_code=204)
def delete_list(list_id: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    db.delete(find_list(db, user, list_id, owner_only=True))
    db.commit()
    return Response(status_code=204)


@router.get("/{list_id}/items")
def list_items(list_id: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    todo = find_list(db, user, list_id)
    items = db.scalars(select(Item).where(Item.list_id == todo.id).order_by(Item.position, Item.id)).all()
    return [item_json(i) for i in items]


@router.post("/{list_id}/items", status_code=201)
def add_item(list_id: str, body: NewItem, user: User = Depends(require_user), db: Session = Depends(get_db)):
    todo = find_list(db, user, list_id)
    last = db.scalar(select(func.max(Item.position)).where(Item.list_id == todo.id)) or 0
    item = Item(list_id=todo.id, text=clean_text(body.text, "Item", 500),
                due_date=check_due_date(body.due_date), position=last + 1)  # new items go to the end
    db.add(item)
    db.commit()
    return item_json(item)


@router.put("/{list_id}/items/order")
def reorder_items(list_id: str, body: OrderBody, user: User = Depends(require_user), db: Session = Depends(get_db)):
    """Puts the given items in the given order. The list may be only the items the person
    can see (for example the Open filter); they swap among the places they already hold and
    every other item keeps its place."""
    todo = find_list(db, user, list_id)
    if not body.ids or len(set(body.ids)) != len(body.ids):
        raise HTTPException(400, "Send each item once.")
    items = {i.id: i for i in db.scalars(select(Item).where(Item.list_id == todo.id))}
    if any(i not in items for i in body.ids):
        raise HTTPException(404, "Item not found.")  # same answer for other people's items
    current = sorted(items.values(), key=lambda i: (i.position, i.id))
    chosen = set(body.ids)
    places = [n for n, i in enumerate(current) if i.id in chosen]
    for place, item_id in zip(places, body.ids):
        current[place] = items[item_id]
    for number, item in enumerate(current, 1):
        item.position = number
    db.commit()
    return [item_json(i) for i in current]


@router.delete("/{list_id}/items/completed")
def clear_completed(list_id: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    todo = find_list(db, user, list_id)
    result = db.execute(delete(Item).where(Item.list_id == todo.id, Item.done.is_(True)))
    db.commit()
    return {"deleted": result.rowcount}


@router.get("/{list_id}/members")
def list_members(list_id: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    todo = find_list(db, user, list_id)
    owner = db.get(User, todo.user_id).identifier
    rows = db.execute(
        select(User.id, User.identifier).join(ListMember, ListMember.user_id == User.id)
        .where(ListMember.list_id == todo.id).order_by(User.identifier)
    ).all()
    return {"owner": owner, "role": "owner" if todo.user_id == user.id else "member",
            "members": [{"id": r[0], "identifier": r[1]} for r in rows]}


@router.post("/{list_id}/members", status_code=201)
def share_list(list_id: str, body: ShareBody, user: User = Depends(require_user), db: Session = Depends(get_db)):
    todo = find_list(db, user, list_id, owner_only=True)
    identifier = (body.identifier or "").strip().lower()
    if not identifier:
        raise HTTPException(400, "Enter the email or username of the person to share with.")
    target = db.scalars(select(User).where(User.identifier == identifier)).first()
    if not target:
        raise HTTPException(404, "No account with that email or username.")
    if target.id == user.id:
        raise HTTPException(400, "That is your own list.")
    already = HTTPException(409, "This list is already shared with that person.")
    if db.get(ListMember, (todo.id, target.id)):
        raise already
    db.add(ListMember(list_id=todo.id, user_id=target.id))
    try:
        db.commit()
    except IntegrityError:  # two requests racing
        db.rollback()
        raise already
    return {"id": target.id, "identifier": target.identifier}


@router.delete("/{list_id}/members/{member}", status_code=204)
def stop_sharing(list_id: str, member: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    """The owner can remove anyone; a member can remove only themselves (use "me")."""
    todo = find_list(db, user, list_id)
    member_id = user.id if member == "me" else parse_id(member)
    if member_id != user.id and todo.user_id != user.id:
        raise HTTPException(403, "Only the person who made this list can remove others.")
    if member_id == todo.user_id:
        raise HTTPException(400, "The owner cannot leave. Delete the list instead.")
    row = db.get(ListMember, (todo.id, member_id))
    if not row:
        raise HTTPException(404, "That person does not have this list.")
    db.delete(row)
    db.commit()
    return Response(status_code=204)
