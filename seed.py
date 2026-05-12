from dotenv import load_dotenv
load_dotenv()

from app.db.core import SessionLocal
from app.users import create_user, UserCreate

db = SessionLocal()

try:
    user = create_user(
        db,
        UserCreate(
            first_name="Ahmed",
            last_name="Admin",
            email="admin@gmail.com",
            password="Strong#12345",
            role="admin",
        )
    )
    print(f"User created: {user.email}")
except ValueError as e:
    print(f"Error: {e}")
finally:
    db.close()