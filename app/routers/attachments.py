from pathlib import Path
from uuid import uuid4
from typing import List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from app import models, schemas, oauth2
from app.database import get_db
from app.permissions import require_task_access, can_edit_task

router = APIRouter(prefix="/tasks/{task_id}/attachments", tags=["Attachments"])
UPLOAD_ROOT = Path("uploads/tasks")
MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024
ALLOWED = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
}


def _task(db, task_id, user):
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    require_task_access(db, task, user)
    return task


@router.get("/", response_model=List[schemas.AttachmentResponse])
def list_attachments(task_id: int, db: Session = Depends(get_db),
                     current_user: models.User = Depends(oauth2.get_current_user)):
    _task(db, task_id, current_user)
    return db.query(models.Attachment).filter(models.Attachment.task_id == task_id).order_by(
        models.Attachment.created_at.desc()).all()


@router.post("/", response_model=schemas.AttachmentResponse, status_code=status.HTTP_201_CREATED)
async def upload_attachment(task_id: int, file: UploadFile = File(...),
                            db: Session = Depends(get_db),
                            current_user: models.User = Depends(oauth2.get_current_user)):
    task = _task(db, task_id, current_user)
    if not can_edit_task(db, task, current_user):
        raise HTTPException(status_code=403, detail="You cannot upload attachments to this task")
    if file.content_type not in ALLOWED:
        raise HTTPException(status_code=422, detail="Unsupported attachment type")
    content = await file.read(MAX_ATTACHMENT_SIZE + 1)
    if len(content) > MAX_ATTACHMENT_SIZE:
        raise HTTPException(status_code=413, detail="Attachment must be 10MB or smaller")
    UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{ALLOWED[file.content_type]}"
    path = UPLOAD_ROOT / stored_name
    path.write_bytes(content)
    attachment = models.Attachment(task_id=task_id, uploader_id=current_user.id,
                                   original_name=Path(file.filename or "attachment").name,
                                   stored_name=stored_name, content_type=file.content_type,
                                   size_bytes=len(content))
    db.add(attachment)
    db.flush()
    db.add(models.Activity(user_id=current_user.id, type="attachment_uploaded",
                           message=f"Attachment uploaded: {attachment.original_name}",
                           task_id=task_id, details={"attachment_id": attachment.id}))
    db.commit()
    db.refresh(attachment)
    return attachment


@router.get("/{attachment_id}")
def download_attachment(task_id: int, attachment_id: int, db: Session = Depends(get_db),
                        current_user: models.User = Depends(oauth2.get_current_user)):
    _task(db, task_id, current_user)
    attachment = db.query(models.Attachment).filter(
        models.Attachment.id == attachment_id,
        models.Attachment.task_id == task_id,
    ).first()
    if not attachment:
        raise HTTPException(status_code=404, detail="Attachment not found")
    path = (UPLOAD_ROOT / attachment.stored_name).resolve()
    root = UPLOAD_ROOT.resolve()
    if root not in path.parents:
        raise HTTPException(status_code=404, detail="Attachment not found")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Attachment file not found")
    return FileResponse(path, media_type=attachment.content_type,
                        filename=attachment.original_name)


@router.delete("/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attachment(task_id: int, attachment_id: int, db: Session = Depends(get_db),
                      current_user: models.User = Depends(oauth2.get_current_user)):
    task = _task(db, task_id, current_user)
    if not can_edit_task(db, task, current_user):
        raise HTTPException(status_code=403, detail="You cannot delete attachments")
    attachment = db.query(models.Attachment).filter(
        models.Attachment.id == attachment_id,
        models.Attachment.task_id == task_id,
    ).first()
    if not attachment:
        raise HTTPException(status_code=404, detail="Attachment not found")
    path = UPLOAD_ROOT / attachment.stored_name
    db.delete(attachment)
    db.flush()
    db.add(models.Activity(user_id=current_user.id, type="attachment_deleted",
                           message=f"Attachment deleted: {attachment.original_name}",
                           task_id=task_id, details={"attachment_id": attachment.id}))
    db.commit()
    if path.is_file():
        path.unlink()
