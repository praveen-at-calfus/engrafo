"""Seed the database with an HR admin and a couple of employee accounts.

Run inside the backend container:
    docker compose exec backend python scripts/seed.py
"""

from __future__ import annotations

import app.main  # noqa: F401  -- imports every model, populating the mapper registry
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User

SEED_USERS = [
    # The primary HR login. A real address so resolution emails can be checked
    # against a real inbox as well as Mailhog; every other account is fictional.
    {"email": "praveen.patil@calfus.com", "password": "hr12345", "role": "hr", "full_name": "Harper"},
    {
        "email": "alex@hr-vichar.com",
        "password": "emp12345",
        "role": "employee",
        "full_name": "Alex",
    },
    {
        "email": "sam@hr-vichar.com",
        "password": "emp12345",
        "role": "employee",
        "full_name": "Sam",
    },
    # 10 additional employees across departments for richer demo data.
    {"email": "priya@hr-vichar.com", "password": "emp12345", "role": "employee",
     "full_name": "Priya Nair", "department": "Engineering"},
    {"email": "diego@hr-vichar.com", "password": "emp12345", "role": "employee",
     "full_name": "Diego Ramirez", "department": "Engineering"},
    {"email": "mei@hr-vichar.com", "password": "emp12345", "role": "employee",
     "full_name": "Mei Chen", "department": "Product"},
    {"email": "omar@hr-vichar.com", "password": "emp12345", "role": "employee",
     "full_name": "Omar Haddad", "department": "Sales"},
    {"email": "lena@hr-vichar.com", "password": "emp12345", "role": "employee",
     "full_name": "Lena Kowalski", "department": "Marketing"},
    {"email": "tom@hr-vichar.com", "password": "emp12345", "role": "employee",
     "full_name": "Tom Fitzgerald", "department": "Finance"},
    {"email": "aisha@hr-vichar.com", "password": "emp12345", "role": "employee",
     "full_name": "Aisha Bello", "department": "Customer Support"},
    {"email": "noah@hr-vichar.com", "password": "emp12345", "role": "employee",
     "full_name": "Noah Andersen", "department": "Operations"},
    {"email": "yuki@hr-vichar.com", "password": "emp12345", "role": "employee",
     "full_name": "Yuki Tanaka", "department": "Design"},
    {"email": "grace@hr-vichar.com", "password": "emp12345", "role": "hr",
     "full_name": "Grace Okoro", "department": "People Ops"},
    {"email": "admin@hr-vichar.com", "password": "admin12345", "role": "admin",
     "full_name": "Jordan Ellis", "department": "IT"},
    {"email": "priya.admin@hr-vichar.com", "password": "admin12345", "role": "admin",
     "full_name": "Priya Subramaniam", "department": "People Ops"},
]


def main() -> None:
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
                    department=entry.get("department"),
                )
            )
            print(f"created: {entry['email']} ({entry['role']})")
        db.commit()
    finally:
        db.close()
    print("Seed complete.")


if __name__ == "__main__":
    main()
