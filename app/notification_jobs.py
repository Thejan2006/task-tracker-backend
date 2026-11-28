from app.database import SessionLocal
from app.routers.notifications import generate_deadline_notifications_for_db


def run_deadline_job():
    db = SessionLocal()
    try:
        return generate_deadline_notifications_for_db(db)
    finally:
        db.close()


if __name__ == "__main__":
    print(run_deadline_job())
