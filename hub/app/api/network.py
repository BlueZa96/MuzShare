"""Local network preferences and admission of remote MuzShare nodes."""

from datetime import datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import admin_user, current_user
from app.db import get_session
from app.models import NetworkInvite, NetworkPeer, NetworkPreferences, NetworkSharing, User, utcnow

router = APIRouter(prefix="/api/network", tags=["network"])
peer_bearer = HTTPBearer(auto_error=False)


class SettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    share_streams: bool | None = None
    receive_streams: bool | None = None


class SettingsOut(BaseModel):
    share_streams: bool
    receive_streams: bool
    can_manage_sharing: bool


class InviteOut(BaseModel):
    code: str
    expires_at: datetime


class JoinIn(BaseModel):
    code: str = Field(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=100, pattern=r"\S")


class PeerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    joined_at: datetime


class JoinOut(PeerOut):
    token: str


def digest(secret: str) -> str:
    return sha256(secret.encode()).hexdigest()


async def current_peer(credentials: HTTPAuthorizationCredentials | None = Depends(peer_bearer),
                       session: AsyncSession = Depends(get_session, scope="function")) -> NetworkPeer:
    if credentials and len(credentials.credentials) == 43:
        peer = await session.scalar(
            select(NetworkPeer).where(NetworkPeer.token_hash == digest(credentials.credentials))
        )
        if peer is not None:
            return peer
    raise HTTPException(401, "Ключ подключения недействителен", headers={"WWW-Authenticate": "Bearer"})


async def settings_for(session: AsyncSession, user: User) -> SettingsOut:
    sharing = await session.get(NetworkSharing, 1)
    preferences = await session.get(NetworkPreferences, user.id)
    return SettingsOut(
        share_streams=bool(sharing and sharing.enabled),
        receive_streams=bool(preferences and preferences.receive_streams),
        can_manage_sharing=user.is_admin,
    )


@router.get("/settings", response_model=SettingsOut)
async def get_settings(user: User = Depends(current_user),
                       session: AsyncSession = Depends(get_session, scope="function")):
    return await settings_for(session, user)


@router.patch("/settings", response_model=SettingsOut)
async def patch_settings(body: SettingsPatch, user: User = Depends(current_user),
                         session: AsyncSession = Depends(get_session, scope="function")):
    if body.share_streams is not None:
        if not user.is_admin:
            raise HTTPException(403, "Управлять раздачей может только администратор")
        await session.execute(
            insert(NetworkSharing).values(id=1, enabled=body.share_streams).on_conflict_do_update(
                index_elements=[NetworkSharing.id], set_={"enabled": body.share_streams}
            )
        )
    if body.receive_streams is not None:
        await session.execute(
            insert(NetworkPreferences).values(user_id=user.id, receive_streams=body.receive_streams)
            .on_conflict_do_update(
                index_elements=[NetworkPreferences.user_id], set_={"receive_streams": body.receive_streams}
            )
        )
    return await settings_for(session, user)


@router.post("/invites", response_model=InviteOut, status_code=201, dependencies=[Depends(admin_user)])
async def create_invite(response: Response, session: AsyncSession = Depends(get_session, scope="function")):
    now = utcnow()
    code = token_urlsafe(32)
    expires_at = now + timedelta(hours=24)
    await session.execute(delete(NetworkInvite).where(NetworkInvite.expires_at <= now))
    session.add(NetworkInvite(code_hash=digest(code), expires_at=expires_at))
    response.headers["Cache-Control"] = "no-store"
    return InviteOut(code=code, expires_at=expires_at)


@router.post("/join", response_model=JoinOut, status_code=201)
async def join(body: JoinIn, response: Response, session: AsyncSession = Depends(get_session, scope="function")):
    now = utcnow()
    claimed = await session.scalar(
        update(NetworkInvite)
        .where(NetworkInvite.code_hash == digest(body.code), NetworkInvite.used_at.is_(None),
               NetworkInvite.expires_at > now)
        .values(used_at=now)
        .returning(NetworkInvite.id)
    )
    if claimed is None:
        raise HTTPException(404, "Приглашение недействительно или уже использовано")

    token = token_urlsafe(32)
    peer = NetworkPeer(id=uuid4().hex, name=body.name.strip(), token_hash=digest(token), joined_at=now)
    session.add(peer)
    response.headers["Cache-Control"] = "no-store"
    return JoinOut(id=peer.id, name=peer.name, joined_at=peer.joined_at, token=token)


@router.get("/peers", response_model=list[PeerOut], dependencies=[Depends(admin_user)])
async def peers(session: AsyncSession = Depends(get_session, scope="function")):
    return (await session.scalars(select(NetworkPeer).order_by(NetworkPeer.joined_at, NetworkPeer.id))).all()


@router.get("/peer", response_model=PeerOut)
async def peer_status(peer: NetworkPeer = Depends(current_peer)):
    return peer


@router.delete("/peers/{peer_id}", status_code=204, dependencies=[Depends(admin_user)])
async def revoke_peer(peer_id: str, session: AsyncSession = Depends(get_session, scope="function")):
    await session.execute(delete(NetworkPeer).where(NetworkPeer.id == peer_id))
