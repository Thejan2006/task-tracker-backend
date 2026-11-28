from pydantic import BaseModel, EmailStr
from datetime import datetime
from typing import Optional, Literal, List, Dict


# USER SCHEMAS

class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str
    role: Optional[str] = "user"
class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    role: str
    name: Optional[str] = None
    bio: Optional[str] = None
    avatar_url: Optional[str] = None
    is_active: bool = True
    is_admin: bool = False
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# AUTH / TOKEN SCHEMAS

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    username: Optional[str] = None
    category_id: Optional[int] = None
    user_id: Optional[int] = None


# Base Category Schema
class CategoryBase(BaseModel):
    name: str

# Request Schema: Data sent when creating a Category
class CategoryCreate(CategoryBase):
    pass

class CategoryUpdate(BaseModel):
    name: str

# Response Schema: Data returned to the Client
class CategoryResponse(CategoryBase):
    id: int
    user_id: int

    class Config:
        from_attributes = True  # Use from_attributes = True for Pydantic v2 (orm_mode = True for v1)


# TASK SCHEMAS

class TaskCreate(BaseModel):
    title: str
    description: Optional[str] = None
    category_id: Optional[int] = None
    due_date: Optional[datetime] = None
    priority: Optional[Literal["High", "Medium", "Low"]] = None
    status: Literal["todo", "in_progress", "review", "done"] = "todo"
    position: Optional[int] = None
    is_completed: Optional[bool] = None
    project_id: Optional[int] = None
    team_id: Optional[int] = None
    assignee_id: Optional[int] = None

class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    category_id: Optional[int] = None
    due_date: Optional[datetime] = None
    priority: Optional[Literal["High", "Medium", "Low"]] = None
    status: Optional[Literal["todo", "in_progress", "review", "done"]] = None
    position: Optional[int] = None
    is_completed: Optional[bool] = None
    project_id: Optional[int] = None
    team_id: Optional[int] = None
    assignee_id: Optional[int] = None

class TaskStatusUpdate(BaseModel):
    status: Literal["todo", "in_progress", "review", "done", "completed"]

class TaskResponse(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    owner_id: int
    category_id: Optional[int] = None
    due_date: Optional[datetime] = None
    priority: Optional[str] = None
    status: str
    position: int
    is_completed: bool
    created_at: datetime
    updated_at: datetime
    category: Optional[CategoryResponse] = None #  Category details related to the task are returned in a nested format.
    project_id: Optional[int] = None
    team_id: Optional[int] = None
    assignee_id: Optional[int] = None
    subtask_progress: int = 0

    class Config:
        from_attributes = True

class ProfileUpdate(BaseModel):
    name: Optional[str] = None
    bio: Optional[str] = None

class AdminUserResponse(BaseModel):
    id: int
    username: str
    email: str
    name: Optional[str] = None
    is_active: bool
    is_admin: bool
    created_at: Optional[datetime] = None

class AdminUserStatusUpdate(BaseModel):
    is_active: bool

class ActivityResponse(BaseModel):
    id: int
    type: str
    message: str
    task_id: Optional[int] = None
    created_at: datetime
    details: Optional[Dict[str, object]] = None
    class Config:
        from_attributes = True

class DashboardStats(BaseModel):
    total_tasks: int
    completed_tasks: int
    pending_tasks: int
    overdue_tasks: int
    tasks_by_status: Dict[str, int]
    recent_activity: List[ActivityResponse]
    completion_trend: List[Dict[str, object]]
class VerifyOTP(BaseModel):
    email: EmailStr
    otp: str


# Projects
class ProjectCreate(BaseModel):
    name: str
    description: Optional[str] = None
    team_id: Optional[int] = None

class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    team_id: Optional[int] = None

class ProjectResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    owner_id: int
    team_id: Optional[int] = None
    created_at: datetime
    class Config:
        from_attributes = True


# Subtasks
class SubtaskCreate(BaseModel):
    title: str
    description: Optional[str] = None
    position: Optional[int] = None
    is_completed: Optional[bool] = False

class SubtaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    position: Optional[int] = None
    is_completed: Optional[bool] = None

class SubtaskResponse(BaseModel):
    id: int
    task_id: int
    title: str
    description: Optional[str] = None
    is_completed: bool
    position: int
    created_at: datetime
    updated_at: datetime
    class Config:
        from_attributes = True


# Comments
class CommentCreate(BaseModel):
    content: str

class CommentUpdate(BaseModel):
    content: str

class CommentResponse(BaseModel):
    id: int
    task_id: int
    author_id: int
    content: str
    created_at: datetime
    updated_at: datetime
    class Config:
        from_attributes = True


# Attachments and teams
class AttachmentResponse(BaseModel):
    id: int
    task_id: int
    uploader_id: int
    original_name: str
    content_type: str
    size_bytes: int
    created_at: datetime
    class Config:
        from_attributes = True

class TeamCreate(BaseModel):
    name: str
    description: Optional[str] = None

class TeamUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None

class TeamMemberResponse(BaseModel):
    id: int
    team_id: int
    user_id: int
    role: str
    invited_at: datetime
    accepted_at: Optional[datetime] = None
    class Config:
        from_attributes = True

class TeamResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    owner_id: int
    created_at: datetime
    class Config:
        from_attributes = True

class TeamInviteCreate(BaseModel):
    invitee_id: int
    role: Literal["admin", "member"] = "member"

class TeamInvitationResponse(BaseModel):
    id: int
    team_id: int
    invitee_id: int
    token: str
    role: str
    status: str
    created_at: datetime
    expires_at: datetime
    class Config:
        from_attributes = True

class TeamMemberRoleUpdate(BaseModel):
    role: Literal["admin", "member"]


# Time tracking
class TimeSessionResponse(BaseModel):
    id: int
    task_id: int
    user_id: int
    started_at: datetime
    ended_at: Optional[datetime] = None
    elapsed_seconds: Optional[int] = None
    class Config:
        from_attributes = True

class TimeHistoryResponse(BaseModel):
    task_id: int
    total_seconds: int
    sessions: List[TimeSessionResponse]


# Notifications
class NotificationResponse(BaseModel):
    id: int
    task_id: Optional[int] = None
    type: str
    message: str
    is_read: bool
    created_at: datetime
    class Config:
        from_attributes = True
