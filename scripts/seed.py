"""Creates (or resets) the judges' test account.
DATABASE_URL comes from .env. Usage: TEST_USER=judge@example.com TEST_PASSWORD=... python -m scripts.seed"""
import os
import sys

from sqlalchemy import delete

from app.db import Item, TodoList, User, init_db, make_engine
from app.security import hash_password

SAMPLE = {
    "Groceries": [("Rice", False), ("Tomatoes", False), ("Eggs", True)],
    "Launch checklist": [("Deploy the app", True), ("Write the README", True), ("Record demo video", False)],
}


def main() -> None:
    name = os.environ.get("TEST_USER", "").strip().lower()
    password = os.environ.get("TEST_PASSWORD", "")
    if not name or len(password) < 8:
        sys.exit("Set TEST_USER and TEST_PASSWORD (8+ characters).")
    session = init_db(make_engine())()
    session.execute(delete(User).where(User.identifier == name))
    user = User(identifier=name, password_hash=hash_password(password))
    session.add(user)
    session.flush()
    for list_name, items in SAMPLE.items():
        todo = TodoList(user_id=user.id, name=list_name, items=[Item(text=t, done=d) for t, d in items])
        session.add(todo)
    session.commit()
    print(f"Test account ready: {name}")


if __name__ == "__main__":
    main()
