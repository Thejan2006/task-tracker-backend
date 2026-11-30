from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app import models, schemas, oauth2
from app.database import get_db
from app.permissions import require_task_access, can_edit_task

subtasks_router = APIRouter(prefix="/tasks/{task_id}/subtasks", tags=["Subtasks"])
comments_router = APIRouter(prefix="/tasks/{task_id}/comments", tags=["Comments"])


def _task(db, task_id, user):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    require_task_access(db, task, user)
    return task


@subtasks_router.get("/", response_model=List[schemas.SubtaskResponse])
def list_subtasks(task_id: int, db: Session = Depends(get_db),
                  current_user: models.User = Depends(oauth2.get_current_user)):
    _task(db, task_id, current_user)
    return db.query(models.Subtask).filter(models.Subtask.task_id == task_id).order_by(
        models.Subtask.position, models.Subtask.id).all()


@subtasks_router.post("/", response_model=schemas.SubtaskResponse, status_code=status.HTTP_201_CREATED)
def create_subtask(task_id: int, payload: schemas.SubtaskCreate, db: Session = Depends(get_db),
                   current_user: models.User = Depends(oauth2.get_current_user)):
    task = _task(db, task_id, current_user)
    if not can_edit_task(db, task, current_user):
        raise HTTPException(status_code=403, detail="You cannot edit this task")
    position = payload.position
    siblings = db.query(models.Subtask).filter(models.Subtask.task_id == task_id).count()
    position = position if position is not None and 0 <= position <= siblings else siblings
    subtask = models.Subtask(task_id=task_id, title=payload.title,
                             description=payload.description, is_completed=payload.is_completed or False,
                             position=position)
    db.add(subtask)
    db.flush()
    db.query(models.Subtask).filter(models.Subtask.task_id == task_id,
                                     models.Subtask.id != subtask.id,
                                     models.Subtask.position >= position).update(
        {models.Subtask.position: models.Subtask.position + 1}, synchronize_session=False)
    db.add(models.Activity(user_id=current_user.id, type="subtask_created",
                           message=f"Subtask created: {subtask.title}", task_id=task_id,
                           details={"subtask_id": subtask.id}))
    db.commit()
    db.refresh(subtask)
    return subtask


@subtasks_router.put("/{subtask_id}", response_model=schemas.SubtaskResponse)
def update_subtask(task_id: int, subtask_id: int, payload: schemas.SubtaskUpdate,
                   db: Session = Depends(get_db),
                   current_user: models.User = Depends(oauth2.get_current_user)):
    task = _task(db, task_id, current_user)
    if not can_edit_task(db, task, current_user):
        raise HTTPException(status_code=403, detail="You cannot edit this task")
    subtask = db.query(models.Subtask).filter(
        models.Subtask.id == subtask_id,
        models.Subtask.task_id == task_id,
    ).first()
    if not subtask:
        raise HTTPException(status_code=404, detail="Subtask not found")
    old_completed = subtask.is_completed
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(subtask, key, value)
    if old_completed is not subtask.is_completed:
        db.add(models.Activity(user_id=current_user.id,
                               type="subtask_completed" if subtask.is_completed else "subtask_updated",
                               message=f"Subtask {'completed' if subtask.is_completed else 'updated'}: {subtask.title}",
                               task_id=task_id,
                               details={"subtask_id": subtask.id, "completed": subtask.is_completed}))
    db.commit()
    db.refresh(subtask)
    return subtask


@subtasks_router.delete("/{subtask_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subtask(task_id: int, subtask_id: int, db: Session = Depends(get_db),
                   current_user: models.User = Depends(oauth2.get_current_user)):
    task = _task(db, task_id, current_user)
    if not can_edit_task(db, task, current_user):
        raise HTTPException(status_code=403, detail="You cannot edit this task")
    subtask = db.query(models.Subtask).filter(
        models.Subtask.id == subtask_id,
        models.Subtask.task_id == task_id,
    ).first()
    if not subtask:
        raise HTTPException(status_code=404, detail="Subtask not found")
    old_position = subtask.position
    db.delete(subtask)
    db.flush()
    db.query(models.Subtask).filter(models.Subtask.task_id == task_id,
                                     models.Subtask.position > old_position).update(
        {models.Subtask.position: models.Subtask.position - 1}, synchronize_session=False)
    db.commit()


@comments_router.get("/", response_model=List[schemas.CommentResponse])
def list_comments(task_id: int, db: Session = Depends(get_db),
                  current_user: models.User = Depends(oauth2.get_current_user)):
    _task(db, task_id, current_user)
    return db.query(models.Comment).filter(models.Comment.task_id == task_id).order_by(
        models.Comment.created_at.asc()).all()


@comments_router.post("/", response_model=schemas.CommentResponse, status_code=status.HTTP_201_CREATED)
def create_comment(task_id: int, payload: schemas.CommentCreate, db: Session = Depends(get_db),
                   current_user: models.User = Depends(oauth2.get_current_user)):
    task = _task(db, task_id, current_user)
    comment = models.Comment(task_id=task_id, author_id=current_user.id, content=payload.content)
    db.add(comment)
    db.flush()
    db.add(models.Activity(user_id=current_user.id, type="comment_added",
                           message="Comment added", task_id=task_id,
                           details={"comment_id": comment.id}))
    # Notify the task owner and assignee, excluding the comment author.
    recipient_ids = {uid for uid in (task.owner_id, task.assignee_id) if uid and uid != current_user.id}
    for recipient_id in recipient_ids:
        db.add(models.Notification(user_id=recipient_id, task_id=task_id,
                                   type="new_comment", message=f"New comment on task: {task.title}",
                                   dedupe_key=f"comment:{comment.id}:{recipient_id}"))
    db.commit()
    db.refresh(comment)
    return comment


@comments_router.put("/{comment_id}", response_model=schemas.CommentResponse)
def update_comment(task_id: int, comment_id: int, payload: schemas.CommentUpdate,
                   db: Session = Depends(get_db),
                   current_user: models.User = Depends(oauth2.get_current_user)):
    _task(db, task_id, current_user)
    comment = db.query(models.Comment).filter(
        models.Comment.id == comment_id,
        models.Comment.task_id == task_id,
    ).first()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    if comment.author_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Only the comment author or an administrator can edit it")
    comment.content = payload.content
    db.commit()
    db.refresh(comment)
    return comment


@comments_router.delete("/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_comment(task_id: int, comment_id: int, db: Session = Depends(get_db),
                   current_user: models.User = Depends(oauth2.get_current_user)):
    _task(db, task_id, current_user)
    comment = db.query(models.Comment).filter(
        models.Comment.id == comment_id,
        models.Comment.task_id == task_id,
    ).first()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    if comment.author_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Only the comment author or an administrator can delete it")
    db.delete(comment)
    db.commit()
