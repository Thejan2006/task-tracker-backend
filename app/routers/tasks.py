from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import func
from app import models, schemas, oauth2
from app.database import get_db
from app.permissions import can_access_task, can_edit_task, require_task_access, team_member

router = APIRouter(prefix="/tasks", tags=["Tasks"])
VALID_STATUSES = ("todo", "in_progress", "review", "done")

def _record(db, user_id, event_type, message, task_id=None, details=None):
    db.add(models.Activity(user_id=user_id, type=event_type, message=message, task_id=task_id, details=details))

def _reindex(db, owner_id, column):
    tasks = (db.query(models.Task)
             .filter(models.Task.owner_id == owner_id, models.Task.status == column)
             .order_by(models.Task.position, models.Task.id).all())
    for index, item in enumerate(tasks):
        item.position = index

def _insert_at(db, task, requested_position):
    siblings = (db.query(models.Task)
                .filter(models.Task.owner_id == task.owner_id,
                        models.Task.status == task.status,
                        models.Task.id != task.id)
                .order_by(models.Task.position, models.Task.id).all())
    position = requested_position if requested_position is not None and 0 <= requested_position <= len(siblings) else len(siblings)
    siblings.insert(position, task)
    for index, item in enumerate(siblings):
        item.position = index

@router.post("/", response_model=schemas.TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(task: schemas.TaskCreate, db: Session = Depends(get_db),
                current_user: models.User = Depends(oauth2.get_current_user)):
    values = task.model_dump()
    requested_position = values.pop("position")
    if values.get("category_id") is not None and not db.query(models.Category).filter(
        models.Category.id == values["category_id"], models.Category.user_id == current_user.id
    ).first():
        raise HTTPException(status_code=404, detail="Category not found")
    if values.get("project_id") is not None:
        project = db.query(models.Project).filter(models.Project.id == values["project_id"]).first()
        if not project or (project.owner_id != current_user.id and not (project.team_id and team_member(db, project.team_id, current_user.id))):
            raise HTTPException(status_code=404, detail="Project not found")
    if values.get("team_id") is not None and not team_member(db, values["team_id"], current_user.id):
        raise HTTPException(status_code=403, detail="Team membership required")
    if values.get("assignee_id") is not None:
        assignee_id = values["assignee_id"]
        if assignee_id != current_user.id:
            team_id = values.get("team_id")
            if not team_id or not team_member(db, team_id, assignee_id):
                raise HTTPException(status_code=400, detail="Assignee must be a member of the team")
    values["status"] = values["status"] or "todo"
    values["is_completed"] = values["status"] == "done"
    new_task = models.Task(**values, owner_id=current_user.id, position=0)
    db.add(new_task)
    db.flush()
    _insert_at(db, new_task, requested_position)
    _record(db, current_user.id, "task_created", f"Task created: {new_task.title}", new_task.id)
    db.commit()
    db.refresh(new_task)
    return new_task

@router.get("/", response_model=List[schemas.TaskResponse])
def get_tasks(db: Session = Depends(get_db), current_user: models.User = Depends(oauth2.get_current_user),
              limit: int = 100, skip: int = 0, search: Optional[str] = None,
              is_completed: Optional[bool] = None, category_id: Optional[int] = None,
              project_id: Optional[int] = None):
    query = db.query(models.Task)
    if not current_user.is_admin:
        team_ids = [m.team_id for m in db.query(models.TeamMember).filter(
            models.TeamMember.user_id == current_user.id,
            models.TeamMember.accepted_at.is_not(None),
        ).all()]
        query = query.filter(
            (models.Task.owner_id == current_user.id) |
            (models.Task.assignee_id == current_user.id) |
            (models.Task.team_id.in_(team_ids) if team_ids else False)
        )
    if search:
        query = query.filter(models.Task.title.ilike(f"%{search}%"))
    if is_completed is not None:
        query = query.filter(models.Task.is_completed == is_completed)
    if category_id is not None:
        query = query.filter(models.Task.category_id == category_id)
    if project_id is not None:
        query = query.filter(models.Task.project_id == project_id)
    return (query.order_by(models.Task.status, models.Task.position, models.Task.id)
            .offset(skip).limit(min(limit, 1000)).all())

@router.put("/{id}", response_model=schemas.TaskResponse)
def update_task(id: int, updated_task: schemas.TaskUpdate, db: Session = Depends(get_db),
                current_user: models.User = Depends(oauth2.get_current_user)):
    task = db.query(models.Task).filter(models.Task.id == id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    require_task_access(db, task, current_user)
    if not can_edit_task(db, task, current_user):
        raise HTTPException(status_code=403, detail="You cannot edit this task")
    values = updated_task.model_dump(exclude_unset=True)
    if values.get("category_id") is not None and not db.query(models.Category).filter(
        models.Category.id == values["category_id"], models.Category.user_id == current_user.id
    ).first():
        raise HTTPException(status_code=404, detail="Category not found")
    if values.get("project_id") is not None:
        project = db.query(models.Project).filter(models.Project.id == values["project_id"]).first()
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
    if values.get("assignee_id") is not None:
        team_id = values.get("team_id", task.team_id)
        if values["assignee_id"] is not None and (not team_id or not team_member(db, team_id, values["assignee_id"])):
            raise HTTPException(status_code=400, detail="Assignee must be a member of the team")
    old_status = task.status
    old_priority = task.priority
    old_due_date = task.due_date
    old_assignee_id = task.assignee_id
    requested_position = values.pop("position", None)
    new_status = values.get("status", task.status)
    if new_status not in VALID_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid task status")
    for key, value in values.items():
        setattr(task, key, value)
    task.status = new_status
    task.is_completed = new_status == "done"
    if old_status != new_status:
        task.position = 0
        _reindex(db, current_user.id, old_status)
        _insert_at(db, task, requested_position)
    elif requested_position is not None:
        _insert_at(db, task, requested_position)
    else:
        _reindex(db, current_user.id, task.status)
    event_type = "task_completed" if task.status == "done" and old_status != "done" else "task_updated"
    changes = {}
    if old_status != task.status:
        changes["status"] = {"from": old_status, "to": task.status}
    if old_priority != task.priority:
        changes["priority"] = {"from": old_priority, "to": task.priority}
    if old_due_date != task.due_date:
        changes["due_date"] = {"from": old_due_date.isoformat() if old_due_date else None,
                               "to": task.due_date.isoformat() if task.due_date else None}
    if old_assignee_id != task.assignee_id:
        changes["assignee_id"] = {"from": old_assignee_id, "to": task.assignee_id}
    _record(db, current_user.id, event_type,
            f"Task {'completed' if event_type == 'task_completed' else 'updated'}: {task.title}",
            task.id, changes)
    if old_assignee_id != task.assignee_id and task.assignee_id:
        db.add(models.Notification(user_id=task.assignee_id, task_id=task.id,
                                   type="task_assigned",
                                   message=f"You were assigned to task: {task.title}",
                                   dedupe_key=f"assigned:{task.id}:{task.assignee_id}:{task.updated_at.isoformat()}"))
    db.commit()
    db.refresh(task)
    return task

@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(id: int, db: Session = Depends(get_db),
                current_user: models.User = Depends(oauth2.get_current_user)):
    task = db.query(models.Task).filter(models.Task.id == id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    require_task_access(db, task, current_user)
    if not can_edit_task(db, task, current_user):
        raise HTTPException(status_code=403, detail="You cannot delete this task")
    old_status = task.status
    _record(db, current_user.id, "task_deleted", f"Task deleted: {task.title}", task.id)
    db.delete(task)
    db.flush()
    _reindex(db, current_user.id, old_status)
    db.commit()

@router.get("/{id}", response_model=schemas.TaskResponse)
def get_task(id: int, db: Session = Depends(get_db),
             current_user: models.User = Depends(oauth2.get_current_user)):
    task = db.query(models.Task).filter(models.Task.id == id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    require_task_access(db, task, current_user)
    return task

@router.patch("/{id}/status", response_model=schemas.TaskResponse)
def update_task_status(id: int, status_update: schemas.TaskStatusUpdate,
                       db: Session = Depends(get_db),
                       current_user: models.User = Depends(oauth2.get_current_user)):
    raw_status = status_update.status
    aliases = {"completed": "done", "todo": "todo", "in_progress": "in_progress", "review": "review", "done": "done"}
    new_status = aliases.get(raw_status)
    if new_status is None:
        raise HTTPException(status_code=422, detail="Invalid task status")
    task = db.query(models.Task).filter(models.Task.id == id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    require_task_access(db, task, current_user)
    if not can_edit_task(db, task, current_user):
        raise HTTPException(status_code=403, detail="You cannot update this task")
    old_status = task.status
    task.status = new_status
    task.is_completed = new_status == "done"
    if old_status != new_status:
        task.position = 0
        _reindex(db, current_user.id, old_status)
        _insert_at(db, task, None)
    _record(db, current_user.id,
            "task_status_changed" if old_status != new_status else "task_updated",
            f"Task status changed from {old_status} to {new_status}: {task.title}",
            task.id, {"status": {"from": old_status, "to": new_status}})
    db.commit()
    db.refresh(task)
    return task

@router.get("/{id}/activity", response_model=List[schemas.ActivityResponse])
def get_task_activity(id: int, db: Session = Depends(get_db),
                      current_user: models.User = Depends(oauth2.get_current_user)):
    task = db.query(models.Task).filter(models.Task.id == id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    require_task_access(db, task, current_user)
    return (db.query(models.Activity).filter(models.Activity.task_id == id)
            .order_by(models.Activity.created_at.desc()).all())

@router.get("/admin/all", response_model=List[schemas.TaskResponse])
def get_all_tasks_for_admin(db: Session = Depends(get_db),
                            _admin_user: models.User = Depends(oauth2.require_admin)):
    return db.query(models.Task).order_by(models.Task.status, models.Task.position).all()
