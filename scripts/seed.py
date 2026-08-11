"""Seed the database with an HR admin and a couple of employee accounts.

Run inside the backend container:
    docker compose exec backend python scripts/seed.py
"""

from __future__ import annotations

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import init_database
from app.models.user import User

SEED_USERS = [
    {"email": "hr@engrafo.com", "password": "hr12345", "role": "hr", "full_name": "Harper (HR)"},
    {
        "email": "alex@engrafo.com",
        "password": "emp12345",
        "role": "employee",
        "full_name": "Alex (Employee)",
    },
    {
        "email": "sam@engrafo.com",
        "password": "emp12345",
        "role": "employee",
        "full_name": "Sam (Employee)",
    },
]


def main() -> None:
    init_database()
    db = SessionLocal()
    try:
        for entry in SEED_USERS:
            if db.query(User).filter(User.email == entry["email"]).first() is not None:
                print(f"exists: {entry['email']}")
                continue
            db.add(
                User(
                    email=entry["email"],
                    hashed_password=hash_password(entry["password"]),
                    role=entry["role"],
                    full_name=entry["full_name"],
                )
            )
            print(f"created: {entry['email']} ({entry['role']})")
        db.commit()
    finally:
        db.close()
    print("Seed complete.")


if __name__ == "__main__":
    main()
