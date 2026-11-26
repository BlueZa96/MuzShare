import asyncio

from fastapi import FastAPI

from app.api.network import router
from app.auth import current_user
from app.db import dispose, init_engine, session_scope
from app.models import User
from tests.support import app_client


async def test_network_preferences_and_peer_admission(hub_env, db_file):
    init_engine(db_file)
    try:
        async with session_scope() as session:
            admin = User(nd_username="owner", nd_password_enc="", is_admin=True)
            guest = User(nd_username="guest", nd_password_enc="")
            session.add_all([admin, guest])

        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[current_user] = lambda: guest
        async with app_client(app, login=None) as client:
            settings = "/api/network/settings"
            defaults = (await client.get(settings)).json()
            assert defaults == {"share_streams": False, "receive_streams": False, "can_manage_sharing": False}
            assert (await client.patch(settings, json={"share_streams": True})).status_code == 403
            assert (await client.post("/api/network/invites")).status_code == 403
            assert (await client.patch(settings, json={"receive_streams": True})).json()["receive_streams"]

            app.dependency_overrides[current_user] = lambda: admin
            assert (await client.patch(settings, json={"share_streams": True})).json() == {
                "share_streams": True, "receive_streams": False, "can_manage_sharing": True,
            }
            invite = await client.post("/api/network/invites")
            assert invite.status_code == 201
            payload = {"code": invite.json()["code"], "name": "Друг"}
            responses = await asyncio.gather(
                client.post("/api/network/join", json=payload),
                client.post("/api/network/join", json=payload),
            )
            assert sorted(r.status_code for r in responses) == [201, 404]
            peer = next(r.json() for r in responses if r.status_code == 201)
            headers = {"Authorization": "Bearer " + peer.pop("token")}
            assert (await client.get("/api/network/peers")).json() == [peer]
            assert (await client.get("/api/network/peer", headers=headers)).json() == peer
            assert (await client.delete(f"/api/network/peers/{peer['id']}")).status_code == 204
            assert (await client.get("/api/network/peer", headers=headers)).status_code == 401
    finally:
        await dispose()
