from fastapi import HTTPException
from sqlalchemy.orm import Session
from app import models


def team_member(db: Session, team_id: int, user_id: int):
    return db.query(models.TeamMember).filter(
        models.TeamMember.team_id == team_id,
        models.TeamMember.user_id == user_id,
        models.TeamMember.accepted_at.is_not(None),
    ).first()


def team_role(db: Session, team_id: int, user_id: int):
    member = team_member(db, team_id, user_id)
    return member.role if member else None


def require_team_admin(db: Session, team_id: int, user_id: int, app_user=None):
    team = db.query(models.Team).filter(models.Team.id == team_id).first()
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
    role = team_role(db, team_id, user_id)
    if team.owner_id != user_id and role not in ("owner", "admin"):
        raise HTTPException(status_code=403, detail="Team administrator permission required")
    return team


def can_access_task(db: Session, task: models.Task, user: models.User):
    if user.is_admin or task.owner_id == user.id or task.assignee_id == user.id:
        return True
    if task.team_id:
        return team_member(db, task.team_id, user.id) is not None
    return False


def require_task_access(db: Session, task: models.Task, user: models.User):
    if not can_access_task(db, task, user):
        raise HTTPException(status_code=404, detail="Task not found")


def can_edit_task(db: Session, task: models.Task, user: models.User):
    if user.is_admin or task.owner_id == user.id or task.assignee_id == user.id:
        return True
    if task.team_id:
        role = team_role(db, task.team_id, user.id)
        if role in ("owner", "admin"):
            return True
    return False
