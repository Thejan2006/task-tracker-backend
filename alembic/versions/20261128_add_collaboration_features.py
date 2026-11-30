"""Add projects, subtasks, comments, attachments, teams, timers, and notifications.

Revision ID: 20261128_collaboration
"""
from alembic import op
import sqlalchemy as sa


revision = "20261128_collaboration"
down_revision = "20260914_task_timestamps"
branch_labels = None
depends_on = None


def _ensure_index(table_name, index_name, columns, unique=False):
    inspector = sa.inspect(op.get_bind())
    if table_name not in inspector.get_table_names():
        raise RuntimeError(f"Cannot create index {index_name}: table {table_name} is missing")

    indexes = {index["name"]: index for index in inspector.get_indexes(table_name)}
    existing = indexes.get(index_name)
    if existing:
        existing_columns = tuple(existing.get("column_names") or ())
        if existing_columns != tuple(columns) or bool(existing["unique"]) != unique:
            raise RuntimeError(
                f"Existing index {index_name} on {table_name} has an unexpected definition"
            )
        return

    op.create_index(index_name, table_name, columns, unique=unique)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    missing_dependencies = {"users", "tasks"} - tables
    if missing_dependencies:
        raise RuntimeError(
            "Cannot add collaboration features; required tables are missing: "
            + ", ".join(sorted(missing_dependencies))
        )

    if "teams" not in tables:
        op.create_table(
            "teams",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        )
    if "projects" not in tables:
        op.create_table(
            "projects",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        )

    if "team_members" not in tables:
        op.create_table(
            "team_members",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("role", sa.String(), nullable=False, server_default="member"),
            sa.Column("invited_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("team_id", "user_id", name="uq_team_member"),
        )

    if "team_invitations" not in tables:
        op.create_table(
            "team_invitations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
            sa.Column("inviter_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("invitee_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("token", sa.String(), nullable=False),
            sa.Column("role", sa.String(), nullable=False, server_default="member"),
            sa.Column("status", sa.String(), nullable=False, server_default="pending"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("token", name="uq_team_invitations_token"),
        )

    if "tasks" in inspector.get_table_names():
        task_columns = {c["name"] for c in inspector.get_columns("tasks")}
        if "project_id" not in task_columns:
            op.add_column("tasks", sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True))
        if "team_id" not in task_columns:
            op.add_column("tasks", sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id", ondelete="SET NULL"), nullable=True))
        if "assignee_id" not in task_columns:
            op.add_column("tasks", sa.Column("assignee_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))

    if "activities" in inspector.get_table_names():
        activity_columns = {c["name"] for c in inspector.get_columns("activities")}
        if "details" not in activity_columns:
            op.add_column("activities", sa.Column("details", sa.JSON(), nullable=True))

    for table_name, columns in (
        ("subtasks", [
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("title", sa.String(), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("is_completed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        ]),
        ("comments", [
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        ]),
        ("attachments", [
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("uploader_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("original_name", sa.String(), nullable=False),
            sa.Column("stored_name", sa.String(), nullable=False),
            sa.Column("content_type", sa.String(), nullable=False),
            sa.Column("size_bytes", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("stored_name", name="uq_attachments_stored_name"),
        ]),
        ("time_sessions", [
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("elapsed_seconds", sa.Integer(), nullable=True),
        ]),
        ("notifications", [
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
            sa.Column("type", sa.String(), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("dedupe_key", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        ]),
    ):
        if table_name not in inspector.get_table_names():
            op.create_table(table_name, *columns)

    _ensure_index("projects", "ix_projects_owner_team", ["owner_id", "team_id"])
    _ensure_index("team_members", "ix_team_members_team_role", ["team_id", "role"])
    _ensure_index("team_invitations", "ix_team_invitations_token", ["token"], unique=True)
    _ensure_index("subtasks", "ix_subtasks_task_position", ["task_id", "position"])
    _ensure_index("comments", "ix_comments_task_created", ["task_id", "created_at"])
    _ensure_index("time_sessions", "ix_time_sessions_task_user", ["task_id", "user_id"])
    _ensure_index("notifications", "ix_notifications_user_created", ["user_id", "created_at"])


def downgrade():
    for name in ("ix_notifications_user_created", "ix_time_sessions_task_user",
                 "ix_comments_task_created", "ix_subtasks_task_position"):
        op.drop_index(name, if_exists=True)
    for table in ("notifications", "time_sessions", "attachments", "comments", "subtasks",
                  "team_invitations", "team_members", "projects", "teams"):
        op.drop_table(table, if_exists=True)
    for name in ("assignee_id", "team_id", "project_id"):
        op.drop_column("tasks", name, if_exists=True)
