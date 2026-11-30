from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app import models, schemas, oauth2
from app.database import get_db
from app.permissions import require_task_access

router = APIRouter(prefix="/tasks/{task_id}/time", tags=["Time Tracking"])


def _task(db, task_id, user):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    require_task_access(db, task, user)
    return task


@router.post("/start", response_model=schemas.TimeSessionResponse, status_code=status.HTTP_201_CREATED)
def start_timer(task_id: int, db: Session = Depends(get_db),
                current_user: models.User = Depends(oauth2.get_current_user)):
    _task(db, task_id, current_user)
    active = db.query(models.TimeSession).filter(
        models.TimeSession.user_id == current_user.id,
        models.TimeSession.ended_at.is_(None),
    ).first()
    if active:
        raise HTTPException(status_code=409, detail="You already have an active timer")
    session = models.TimeSession(task_id=task_id, user_id=current_user.id,
                                 started_at=datetime.now(timezone.utc))
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.post("/stop", response_model=schemas.TimeSessionResponse)
def stop_timer(task_id: int, db: Session = Depends(get_db),
               current_user: models.User = Depends(oauth2.get_current_user)):
    _task(db, task_id, current_user)
    session = db.query(models.TimeSession).filter(
        models.TimeSession.task_id == task_id,
        models.TimeSession.user_id == current_user.id,
        models.TimeSession.ended_at.is_(None),
    ).first()
    if not session:
        raise HTTPException(status_code=404, detail="Active timer not found")
    ended = datetime.now(timezone.utc)
    started = session.started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    session.ended_at = ended
    session.elapsed_seconds = max(0, int((ended - started).total_seconds()))
    db.commit()
    db.refresh(session)
    return session


@router.get("/history", response_model=schemas.TimeHistoryResponse)
def time_history(task_id: int, db: Session = Depends(get_db),
                 current_user: models.User = Depends(oauth2.get_current_user)):
    _task(db, task_id, current_user)
    sessions = db.query(models.TimeSession).filter(
        models.TimeSession.task_id == task_id,
    ).order_by(models.TimeSession.started_at.desc()).all()
    total = 0
    now = datetime.now(timezone.utc)
    for session in sessions:
        if session.elapsed_seconds is not None:
            total += session.elapsed_seconds
        elif session.ended_at is None:
            started = session.started_at
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            total += max(0, int((now - started).total_seconds()))
    return {"task_id": task_id, "total_seconds": total, "sessions": sessions}
