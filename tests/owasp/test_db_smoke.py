from app.db.core import SessionLocal
from app.db.models import User

def test_db_smoke():
    db = SessionLocal()
    try:
        u = User(
            first_name="User",
            last_name="Smoke",
            email="user_smoke@example.com",
            password_hash="hash",
            role="candidate",
            account_status="active",
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        assert u.id > 0
        # cleanup so the test can run again
        db.delete(u)
        db.commit()
    finally:
        db.close()
