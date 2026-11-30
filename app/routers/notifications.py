from datetime import datetime, timedelta, timezone
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app import models, schemas, oauth2
from app.database import get_db

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("/", response_model=List[schemas.NotificationResponse])
def list_notifications(db: Session = Depends(get_db),
                       current_user: models.User = Depends(oauth2.get_current_user),
                       unread_only: bool = False):
    query = db.query(models.Notification).filter(models.Notification.user_id == current_user.id)
    if unread_only:
        query = query.filter(models.Notification.is_read.is_(False))
    return query.order_by(models.Notification.created_at.desc()).all()


@router.get("/unread-count")
def unread_count(db: Session = Depends(get_db),
                 current_user: models.User = Depends(oauth2.get_current_user)):
    count = db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id,
        models.Notification.is_read.is_(False),
    ).count()
    return {"unread_count": count}


@router.patch("/{notification_id}/read", response_model=schemas.NotificationResponse)
def mark_read(notification_id: int, db: Session = Depends(get_db),
              current_user: models.User = Depends(oauth2.get_current_user)):
    notification = db.query(models.Notification).filter(
        models.Notification.id == notification_id,
        models.Notification.user_id == current_user.id,
    ).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")
    notification.is_read = True
    db.commit()
    db.refresh(notification)
    return notification


@router.post("/read-all")
def mark_all_read(db: Session = Depends(get_db),
                  current_user: models.User = Depends(oauth2.get_current_user)):
    count = db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id,
        models.Notification.is_read.is_(False),
    ).update({models.Notification.is_read: True}, synchronize_session=False)
    db.commit()
    return {"marked_read": count}


@router.post("/generate-deadline")
def generate_deadline_notifications(db: Session = Depends(get_db),
                                    current_user: models.User = Depends(oauth2.get_current_user)):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Administrator permission required")
    return generate_deadline_notifications_for_db(db)


def generate_deadline_notifications_for_db(db: Session):
    now = datetime.now(timezone.utc)
    approaching = now + timedelta(hours=48)
    tasks = db.query(models.Task).filter(
        models.Task.is_completed.is_(False),
        models.Task.due_date.is_not(None),
    ).all()
    created = 0
    for task in tasks:
        due = task.due_date
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        recipient_ids = {task.owner_id}
        if task.assignee_id:
            recipient_ids.add(task.assignee_id)
        if due < now:
            kind = "task_overdue"
            key = f"overdue:{task.id}:{due.date().isoformat()}"
            message = f"Task is overdue: {task.title}"
        elif due <= approaching:
            kind = "task_deadline_approaching"
            key = f"deadline:{task.id}:{due.date().isoformat()}"
            message = f"Task deadline is approaching: {task.title}"
        else:
            continue
        for recipient_id in recipient_ids:
            dedupe = f"{key}:{recipient_id}"
            exists = db.query(models.Notification).filter(
                models.Notification.dedupe_key == dedupe,
            ).first()
            if not exists:
                db.add(models.Notification(user_id=recipient_id, task_id=task.id,
                                           type=kind, message=message, dedupe_key=dedupe))
                created += 1
    db.commit()
    return {"created": created}
