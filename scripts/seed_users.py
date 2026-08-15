"""
Seed script: create starter staff user accounts.

Creates:
  - 1 admin account
  - 1 reception account
  - 1 doctor account per Doctor row in the database

Safe to run multiple times — skips accounts that already exist (by username).

Usage:
    python scripts/seed_users.py

Credentials printed to stdout for local testing ONLY. In production,
use a secrets manager and never print passwords to stdout.
"""

import sys
import os

# Make sure the project root is on the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.doctor import Doctor
from app.models.user import User, UserRole
from app.services.auth_service import hash_password


def _create_user_if_missing(
    db: Session,
    username: str,
    plain_password: str,
    role: UserRole,
    display_name: str,
    doctor_id=None,
) -> tuple[User, bool]:
    """Create user if username doesn't exist. Returns (user, created)."""
    existing = db.query(User).filter(User.username == username).first()
    if existing:
        return existing, False

    user = User(
        username=username,
        hashed_password=hash_password(plain_password),
        role=role,
        display_name=display_name,
        doctor_id=doctor_id,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user, True


def seed(db: Session) -> None:
    print("=" * 55)
    print("Smart OPD — Seeding staff user accounts")
    print("=" * 55)

    # ── Admin ──────────────────────────────────────────────────
    admin_pass = "admin1234"
    _, created = _create_user_if_missing(
        db,
        username="admin",
        plain_password=admin_pass,
        role=UserRole.admin,
        display_name="System Admin",
    )
    if created:
        print(f"  [CREATED] admin / {admin_pass}  (role: admin)")
    else:
        print("  [SKIP]    admin already exists")

    # ── Reception ──────────────────────────────────────────────
    reception_pass = "reception1234"
    _, created = _create_user_if_missing(
        db,
        username="reception",
        plain_password=reception_pass,
        role=UserRole.reception,
        display_name="Reception Desk",
    )
    if created:
        print(f"  [CREATED] reception / {reception_pass}  (role: reception)")
    else:
        print("  [SKIP]    reception already exists")

    # ── One account per Doctor row ─────────────────────────────
    doctors = db.query(Doctor).order_by(Doctor.created_at).all()
    if not doctors:
        print("  [INFO]    No doctors in database — no doctor accounts created.")
        print("            Run the main seed script first, then re-run this one.")
    else:
        for i, doctor in enumerate(doctors, start=1):
            # Derive a username from the doctor's name: lowercase, spaces→underscore
            base = doctor.name.lower().replace("dr.", "").strip().replace(" ", "_")
            username = f"dr_{base}"
            # Ensure uniqueness if two doctors have the same name
            candidate = username
            suffix = 2
            while db.query(User).filter(User.username == candidate).first():
                candidate = f"{username}_{suffix}"
                suffix += 1
            username = candidate

            plain_pass = f"doctor{i}pass"
            _, created = _create_user_if_missing(
                db,
                username=username,
                plain_password=plain_pass,
                role=UserRole.doctor,
                display_name=doctor.name,
                doctor_id=doctor.id,
            )
            if created:
                print(
                    f"  [CREATED] {username} / {plain_pass}"
                    f"  (role: doctor, doctor_id: {doctor.id})"
                )
            else:
                print(f"  [SKIP]    {username} already exists")

    db.commit()
    print("=" * 55)
    print("Done. DO NOT use these passwords in production.")
    print("=" * 55)


if __name__ == "__main__":
    db = SessionLocal()
    try:
        seed(db)
    except Exception as e:
        db.rollback()
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        db.close()
