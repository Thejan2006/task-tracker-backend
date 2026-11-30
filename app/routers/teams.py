from datetime import datetime, timedelta, timezone
from uuid import uuid4
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app import models, schemas, oauth2
from app.database import get_db
from app.permissions import require_team_admin, team_member

router = APIRouter(prefix="/teams", tags=["Teams"])


@router.post("/", response_model=schemas.TeamResponse, status_code=status.HTTP_201_CREATED)
def create_team(payload: schemas.TeamCreate, db: Session = Depends(get_db),
                current_user: models.User = Depends(oauth2.get_current_user)):
    team = models.Team(name=payload.name, description=payload.description, owner_id=current_user.id)
    db.add(team)
    db.flush()
    db.add(models.TeamMember(team_id=team.id, user_id=current_user.id, role="owner",
                             accepted_at=datetime.now(timezone.utc)))
    db.commit()
    db.refresh(team)
    return team


@router.get("/", response_model=List[schemas.TeamResponse])
def list_teams(db: Session = Depends(get_db),
               current_user: models.User = Depends(oauth2.get_current_user)):
    team_ids = [m.team_id for m in db.query(models.TeamMember).filter(
        models.TeamMember.user_id == current_user.id,
        models.TeamMember.accepted_at.is_not(None),
    ).all()]
    if not team_ids:
        return []
    return db.query(models.Team).filter(models.Team.id.in_(team_ids)).order_by(models.Team.id).all()


@router.get("/{team_id}", response_model=schemas.TeamResponse)
def get_team(team_id: int, db: Session = Depends(get_db),
             current_user: models.User = Depends(oauth2.get_current_user)):
    team = db.query(models.Team).filter(models.Team.id == team_id).first()
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
    if not current_user.is_admin and not team_member(db, team_id, current_user.id):
        raise HTTPException(status_code=404, detail="Team not found")
    return team


@router.put("/{team_id}", response_model=schemas.TeamResponse)
def update_team(team_id: int, payload: schemas.TeamUpdate, db: Session = Depends(get_db),
                current_user: models.User = Depends(oauth2.get_current_user)):
    team = require_team_admin(db, team_id, current_user.id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(team, key, value)
    db.commit()
    db.refresh(team)
    return team


@router.get("/{team_id}/members", response_model=List[schemas.TeamMemberResponse])
def list_members(team_id: int, db: Session = Depends(get_db),
                 current_user: models.User = Depends(oauth2.get_current_user)):
    team = db.query(models.Team).filter(models.Team.id == team_id).first()
    if not team or (not current_user.is_admin and not team_member(db, team_id, current_user.id)):
        raise HTTPException(status_code=404, detail="Team not found")
    return db.query(models.TeamMember).filter(models.TeamMember.team_id == team_id).all()


@router.post("/{team_id}/invitations", response_model=schemas.TeamInvitationResponse, status_code=status.HTTP_201_CREATED)
def invite_member(team_id: int, payload: schemas.TeamInviteCreate, db: Session = Depends(get_db),
                  current_user: models.User = Depends(oauth2.get_current_user)):
    require_team_admin(db, team_id, current_user.id)
    invitee = db.query(models.User).filter(models.User.id == payload.invitee_id,
                                           models.User.is_active.is_(True)).first()
    if not invitee:
        raise HTTPException(status_code=404, detail="User not found")
    if team_member(db, team_id, invitee.id):
        raise HTTPException(status_code=409, detail="User is already a team member")
    existing = db.query(models.TeamInvitation).filter(
        models.TeamInvitation.team_id == team_id,
        models.TeamInvitation.invitee_id == invitee.id,
        models.TeamInvitation.status == "pending",
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="Invitation already pending")
    invitation = models.TeamInvitation(team_id=team_id, inviter_id=current_user.id,
                                       invitee_id=invitee.id, token=uuid4().hex,
                                       role=payload.role,
                                       expires_at=datetime.now(timezone.utc) + timedelta(days=7))
    db.add(invitation)
    db.flush()
    db.add(models.Notification(user_id=invitee.id, type="team_invitation",
                               message=f"You have been invited to join team ID {team_id}",
                               dedupe_key=f"team_invite:{invitation.id}"))
    db.commit()
    db.refresh(invitation)
    return invitation


@router.post("/invitations/{token}/accept", response_model=schemas.TeamMemberResponse)
def accept_invitation(token: str, db: Session = Depends(get_db),
                      current_user: models.User = Depends(oauth2.get_current_user)):
    invitation = db.query(models.TeamInvitation).filter(
        models.TeamInvitation.token == token,
        models.TeamInvitation.status == "pending",
    ).first()
    if not invitation:
        raise HTTPException(status_code=404, detail="Invitation not found")
    if invitation.invitee_id != current_user.id:
        raise HTTPException(status_code=403, detail="This invitation belongs to another user")
    if invitation.expires_at.replace(tzinfo=None) < datetime.now(timezone.utc).replace(tzinfo=None):
        raise HTTPException(status_code=410, detail="Invitation expired")
    existing = team_member(db, invitation.team_id, current_user.id)
    if existing:
        invitation.status = "accepted"
        db.commit()
        db.refresh(existing)
        return existing
    member = models.TeamMember(team_id=invitation.team_id, user_id=current_user.id,
                               role=invitation.role,
                               accepted_at=datetime.now(timezone.utc))
    invitation.status = "accepted"
    db.add(member)
    db.commit()
    db.refresh(member)
    return member


@router.patch("/{team_id}/members/{member_id}", response_model=schemas.TeamMemberResponse)
def change_member_role(team_id: int, member_id: int, payload: schemas.TeamMemberRoleUpdate,
                       db: Session = Depends(get_db),
                       current_user: models.User = Depends(oauth2.get_current_user)):
    require_team_admin(db, team_id, current_user.id)
    member = db.query(models.TeamMember).filter(
        models.TeamMember.id == member_id,
        models.TeamMember.team_id == team_id,
    ).first()
    if not member:
        raise HTTPException(status_code=404, detail="Team member not found")
    if member.role == "owner":
        raise HTTPException(status_code=400, detail="The team owner role cannot be changed")
    member.role = payload.role
    db.commit()
    db.refresh(member)
    return member


@router.delete("/{team_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(team_id: int, member_id: int, db: Session = Depends(get_db),
                  current_user: models.User = Depends(oauth2.get_current_user)):
    require_team_admin(db, team_id, current_user.id)
    member = db.query(models.TeamMember).filter(
        models.TeamMember.id == member_id,
        models.TeamMember.team_id == team_id,
    ).first()
    if not member:
        raise HTTPException(status_code=404, detail="Team member not found")
    if member.role == "owner":
        raise HTTPException(status_code=400, detail="The team owner cannot be removed")
    db.delete(member)
    db.commit()
