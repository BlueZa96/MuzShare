"""Listening to catalog tracks before downloading them (see app/listen.py)."""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from app import listen
from app.api.schemas import DownloadIn, DownloadTrackIn, ListenOut, ListenPrefetchIn, ListenPrefetchOut
from app.auth import admin_user, current_user
from app.db import get_session
from app.models import DownloadItem, PreferredSource, Track, User

router = APIRouter(prefix="/api/listen", tags=["listen"])


class PreferredSourceIn(BaseModel):
    ref: str = Field(min_length=3, max_length=255, pattern=r"^(dz|hm):[^:]+$")
    file_ref: str = Field(min_length=3, max_length=512)
    artist: str = Field(min_length=1, max_length=512)
    title: str = Field(min_length=1, max_length=512)


@router.get("/preferred-source")
async def get_preferred_source(ref: str, user: User = Depends(current_user),
                               session: AsyncSession = Depends(get_session, scope="function")):
    selected = await session.get(PreferredSource, ref)
    if selected is None:
        return {"selected": None}
    item = await session.get(DownloadItem, selected.download_id) if selected.download_id else None
    track = await session.get(Track, selected.track_id) if selected.track_id else None
    return {"selected": {"candidate": selected.candidate, "status": item.status if item else ("done" if track else "legacy"),
                         "error": item.error if item else None, "download_id": selected.download_id,
                         "saved": bool(track)}}


@router.put("/preferred-source")
async def set_preferred_source(body: PreferredSourceIn, user: User = Depends(admin_user),
                               session: AsyncSession = Depends(get_session, scope="function")):
    if not listen.is_file_ref(body.file_ref):
        raise HTTPException(400, "Выберите файл из результатов поиска")
    candidate = await listen.file_candidate(body.file_ref)
    if candidate is None:
        raise HTTPException(404, "Файл не найден, повторите поиск")
    from app.api.downloads import create_batch
    from app.jobs.queue import notify

    current = await session.get(PreferredSource, body.ref)
    if current and current.candidate.get("provider") == candidate.provider and current.candidate.get("provider_id") == candidate.provider_id and current.download_id:
        item = await session.get(DownloadItem, current.download_id)
        if item and item.status not in ("failed", "cancelled", "needs_review"):
            return {"ok": True, "download_id": item.id}
    batch = await create_batch(session, user, DownloadIn(items=[
        DownloadTrackIn(artist=body.artist, title=body.title, catalog_ref=body.ref, candidate=candidate)
    ], force=True), origin="search")
    item = await session.scalar(select(DownloadItem).where(DownloadItem.batch_id == batch.batch_id))
    if item is None:
        raise HTTPException(500, "Не удалось создать загрузку")
    values = {"ref": body.ref, "candidate": candidate.model_dump(mode="json"), "download_id": item.id, "track_id": None,
              "download_required": True}
    await session.execute(insert(PreferredSource).values(**values).on_conflict_do_update(
        index_elements=[PreferredSource.ref], set_={k: values[k] for k in ("candidate", "download_id", "track_id", "download_required")},
    ))
    await session.commit()
    notify()
    return {"ok": True, "download_id": item.id}


@router.delete("/preferred-source")
async def clear_preferred_source(ref: str, user: User = Depends(admin_user),
                                 session: AsyncSession = Depends(get_session, scope="function")):
    await session.execute(delete(PreferredSource).where(PreferredSource.ref == ref))
    await session.commit()
    await listen.forget(ref)
    return {"ok": True}


async def _choose(ref: str) -> listen.Choice:
    try:
        return await listen.choose(ref)
    except listen.ListenError as e:
        raise HTTPException(e.status, str(e)) from e


@router.get("", response_model=ListenOut)
async def resolve(ref: str, user: User = Depends(current_user)):
    """Picks the file (may take a while: providers are searched), then the client plays `stream_url`."""
    c = await _choose(ref)
    cand = c.candidate
    return ListenOut(
        ref=ref,
        kind=c.kind,
        artist=c.artist,
        title=c.title,
        duration_s=c.duration_s,
        provider=cand.provider if cand else None,
        bitrate_kbps=cand.bitrate_kbps if cand else None,
        page_url=cand.page_url if cand else None,
        nd_song_id=c.nd_song_id,
        stream_url=f"/api/listen/stream?ref={quote(ref, safe='')}",
    )


@router.post("/prefetch", response_model=ListenPrefetchOut)
async def prefetch(body: ListenPrefetchIn, user: User = Depends(current_user)):
    """The tracks on the user's screen, top first: the Hub picks their files in the background (replaces the
    previous list)."""
    return ListenPrefetchOut(queued=listen.prefetch(user.id, body.refs))


@router.get("/stream")
async def stream(ref: str, request: Request, q: str | None = None, full: bool = False, user: User = Depends(current_user)):
    """Audio of the chosen file (Range → 206): the library file, the server copy of the picked file (read while
    it downloads), the copy of a file of a source without plain HTTP audio, or a preview proxied from its source.
    `q=mobile`: the light variant for a metered network (Opus copy of a heavy file, `app.light`); the answer says
    which variant it is in `X-HomeMusic-Variant`."""
    rng = request.headers.get("range") or ""
    # the app loads the next tracks of its queue ahead (`X-HomeMusic-Prefetch`): that is no listen yet, its
    # `start` event is (app/api/plays.py), and its server copy waits for those of played tracks
    ahead = request.headers.get("x-homemusic-prefetch") == "1"
    try:
        m = await listen.open_media(ref, rng or None, ahead=ahead, quality=q, full_only=full)
    except listen.ListenError as e:
        raise HTTPException(e.status, str(e)) from e
    if m.choice.kind == "full" and not ahead and (not rng or rng.startswith("bytes=0-")):
        from app.imports.core import listened

        await listened(user.id, ref)  # a track of an economy import is downloaded once listened to
    variant = {"X-HomeMusic-Listen-Kind": m.choice.kind}
    if m.variant:
        variant["X-HomeMusic-Variant"] = m.variant
    if m.path is not None:
        return FileResponse(m.path, media_type=m.media_type, headers={"Cache-Control": "no-store", **variant})
    headers = {**m.headers, "accept-ranges": "bytes", "cache-control": "no-store", **variant}
    if m.body is None:
        return Response(status_code=m.status, headers=headers)
    return StreamingResponse(m.body, status_code=m.status, headers=headers, media_type=m.media_type,
                             background=BackgroundTask(m.close) if m.close else None)
