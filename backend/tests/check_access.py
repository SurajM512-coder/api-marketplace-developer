# Access-control self-check. Read-only: every write it sends must be refused.
# Run from backend/: ./venv/bin/python tests/check_access.py
# shortcut: runs against the dev DB and its existing users; move to pytest + a test DB with the CI/CD step.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from main import app
from database.db import SessionLocal
from database.models import API, User
from schemas.user_schema import UserRole
from services.auth import create_access_token

client = TestClient(app)
db = SessionLocal()


def first(role):
    user = db.query(User).filter(User.role == role, User.is_active == True).first()
    assert user, f"need an active {role.value} user in the DB"
    return user, {"Authorization": f"Bearer {create_access_token({'sub': user.email})}"}


admin, as_admin = first(UserRole.admin)
consumer, as_consumer = first(UserRole.consumer)

# /users: admin only
assert client.get("/users").status_code == 401
assert client.get("/users", headers=as_consumer).status_code == 403
users = client.get("/users", headers=as_admin)
assert users.status_code == 200
assert all("verification_token" not in u for u in users.json())

# /users/{id}: self or admin; role changes and deletes are admin only
assert client.get(f"/users/{admin.id}").status_code == 401
assert client.get(f"/users/{admin.id}", headers=as_consumer).status_code == 403
assert client.get(f"/users/{consumer.id}", headers=as_consumer).status_code == 200
assert client.put(f"/users/{admin.id}", json={"name": "x"}, headers=as_consumer).status_code == 403
assert client.put(f"/users/{consumer.id}", json={"role": "admin"}, headers=as_consumer).status_code == 403
assert client.delete(f"/users/{admin.id}", headers=as_consumer).status_code == 403
assert client.delete(f"/users/{admin.id}").status_code == 401

# Marketplace shows approved APIs only
listed = [a["id"] for a in client.get("/apis", params={"limit": 100}).json()]
assert all(db.get(API, i).status == "approved" for i in listed)
for path in ("popular", "top-rated", "recent"):
    for a in client.get(f"/apis/discovery/{path}").json():
        assert db.get(API, a["api_id"]).status == "approved", path

hidden = db.query(API).filter(API.status != "approved").first()
if hidden:
    assert hidden.id not in listed
    assert client.get(f"/apis/{hidden.id}").status_code == 404
    assert client.post(f"/subscribe/{hidden.id}", headers=as_consumer).status_code == 404

print("access checks passed")
