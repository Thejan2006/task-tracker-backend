from typing import List
from fastapi import APIRouter, Depends, status, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func
from app import models, schemas, oauth2
from app.database import get_db

router = APIRouter(
    prefix="/categories",
    tags=["Categories"]
)

# 1. Creating a Category
@router.post("/", status_code=status.HTTP_201_CREATED, response_model=schemas.CategoryResponse)
def create_category(
    category: schemas.CategoryCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(oauth2.get_current_user)
):
    existing = db.query(models.Category).filter(
        models.Category.user_id == current_user.id,
        func.lower(models.Category.name) == category.name.lower(),
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="Category already exists")
    new_category = models.Category(
        user_id=current_user.id, 
        **category.model_dump() # category.dict() if Pydantic v1
    )
    db.add(new_category)
    db.commit()
    db.refresh(new_category)
    return new_category


# 2. Getting all the User's Categories
@router.get("/", response_model=List[schemas.CategoryResponse])
def get_categories(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(oauth2.get_current_user)
):
    return db.query(models.Category).filter(models.Category.user_id == current_user.id).all()

@router.get("/{category_id}", response_model=schemas.CategoryResponse)
def get_category(category_id: int, db: Session = Depends(get_db),
                 current_user: models.User = Depends(oauth2.get_current_user)):
    category = db.query(models.Category).filter(
        models.Category.id == category_id,
        models.Category.user_id == current_user.id,
    ).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    return category

@router.put("/{category_id}", response_model=schemas.CategoryResponse)
def update_category(category_id: int, payload: schemas.CategoryUpdate, db: Session = Depends(get_db),
                    current_user: models.User = Depends(oauth2.get_current_user)):
    category = db.query(models.Category).filter(
        models.Category.id == category_id,
        models.Category.user_id == current_user.id,
    ).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    duplicate = db.query(models.Category).filter(
        models.Category.user_id == current_user.id,
        func.lower(models.Category.name) == payload.name.lower(),
        models.Category.id != category_id,
    ).first()
    if duplicate:
        raise HTTPException(status_code=409, detail="Category already exists")
    category.name = payload.name
    db.commit()
    db.refresh(category)
    return category

@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: int, db: Session = Depends(get_db),
                    current_user: models.User = Depends(oauth2.get_current_user)):
    category = db.query(models.Category).filter(
        models.Category.id == category_id,
        models.Category.user_id == current_user.id,
    ).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    db.delete(category)
    db.commit()