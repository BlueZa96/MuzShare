from fastapi import FastAPI

from app import listen
from app.api.listen import router
from app.auth import current_user
from app.db import dispose, init_engine, session_scope
from app.models import DownloadItem, PreferredSource, Track, User
from app.providers.base import Candidate
from tests.support import app_client


async def test_preference_is_shared_persistent_and_admin_only(hub_env, db_file):
    init_engine(db_file)
    try:
        async with session_scope() as session:
            admin = User(nd_username="owner", nd_password_enc="", is_admin=True)
            guest = User(nd_username="guest", nd_password_enc="")
            session.add_all([admin, guest])

        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[current_user] = lambda: admin
        candidate = Candidate(provider="ytdlp", provider_id="abcdefghijk", artist="Artist", title="Song",
                              page_url="https://www.youtube.com/watch?v=abcdefghijk")
        await listen.remember_files([candidate])
        async with app_client(app, login=None) as client:
            payload = {"ref": "dz:123", "file_ref": "file:ytdlp:abcdefghijk", "artist": "Artist", "title": "Song"}
            response = await client.put("/api/listen/preferred-source", json=payload)
            assert response.status_code == 200
            download_id = response.json()["download_id"]
            assert (await client.get("/api/listen/preferred-source?ref=dz:123")).json()["selected"]["status"] == "queued"
            async with session_scope() as session:
                track = Track(uid="test-track", path="song.mp3", artist="Artist", title="Song",
                              fingerprint="artist|song", source_url=candidate.page_url)
                session.add(track)
                await session.flush()
                item = await session.get(DownloadItem, download_id)
                item.track_id = track.id
                item.status = "done"
                selected = await session.get(PreferredSource, "dz:123")
                selected.track_id = track.id
            library = hub_env / "library"
            library.mkdir(parents=True, exist_ok=True)
            (library / "song.mp3").write_bytes(b"audio")
            listen._choices.clear()
            choice = await listen.choose("dz:123")
            assert choice.kind == "library"
            assert choice.path.read_bytes() == b"audio"
            assert (await client.get("/api/listen/preferred-source?ref=dz:123")).json()["selected"]["saved"]
            app.dependency_overrides[current_user] = lambda: guest
            assert (await client.delete("/api/listen/preferred-source?ref=dz:123")).status_code == 403
            app.dependency_overrides[current_user] = lambda: admin
            assert (await client.delete("/api/listen/preferred-source?ref=dz:123")).status_code == 200
    finally:
        await listen.reset()
        await dispose()
