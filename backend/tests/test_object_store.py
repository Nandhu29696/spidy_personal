"""Object storage backends (ADR 0044): the local folder and Supabase Storage.

Supabase is a fake here: an httpx MockTransport that answers the Storage REST
routes SPIDY uses, in memory. No network and no Supabase account; the driver
has not been run against a real project yet."""

import base64
import json
import uuid

import httpx
import pytest
from sqlalchemy import select

from app.core import objects
from app.core.config import get_settings
from app.core.objects import LocalBackend, ObjectNotFound, ObjectStoreError, SupabaseBackend
from app.db.models.voice import VoiceConsentRecord, VoiceRecording
from app.household import removal
from app.voice.store import get_store, store_if_configured
from tests.test_household import _owner
from tests.test_voice import V, consent_body, take

KEY = "test-only-service-key"
URL = "https://fake-project.supabase.co"


class FakeSupabaseStorage:
    """The Storage routes SPIDY calls, kept in memory. Every call must carry the service key."""

    def __init__(self, key: str = KEY) -> None:
        self.key = key
        self.buckets: dict[str, bool] = {}  # id -> public
        self.objects: dict[tuple[str, str], bytes] = {}
        self.calls: list[tuple[str, str]] = []
        self.down = False
        self.fail_status: int | None = None
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("fake outage", request=request)
        path = request.url.path.removeprefix("/storage/v1")
        self.calls.append((request.method, path))
        if request.headers.get("apikey") != self.key:
            return httpx.Response(401, json={"error": "unauthorized"})
        if self.fail_status:
            return httpx.Response(self.fail_status, json={"error": "fake failure"})
        parts = path.strip("/").split("/")
        if parts[0] == "bucket":
            if request.method == "GET":
                if parts[1] in self.buckets:
                    return httpx.Response(200, json={"id": parts[1], "public": self.buckets[parts[1]]})
                return httpx.Response(404, json={"error": "Bucket not found"})
            body = json.loads(request.content)
            if body["id"] in self.buckets:
                return httpx.Response(409, json={"error": "Duplicate"})
            self.buckets[body["id"]] = bool(body.get("public"))
            return httpx.Response(200, json={"name": body["id"]})
        if parts[:2] == ["object", "list"]:
            return self._list(parts[2], json.loads(request.content))
        bucket, key = parts[1], "/".join(parts[2:])
        if bucket not in self.buckets:
            return httpx.Response(404, json={"error": "Bucket not found"})
        if request.method == "POST":
            self.objects[(bucket, key)] = request.content
            return httpx.Response(200, json={"Key": f"{bucket}/{key}"})
        if request.method == "GET":
            if (bucket, key) not in self.objects:
                return httpx.Response(400, json={"error": "not_found", "message": "Object not found"})
            return httpx.Response(200, content=self.objects[(bucket, key)])
        if request.method == "DELETE":
            gone = [k for k in json.loads(request.content)["prefixes"] if self.objects.pop((bucket, k), None) is not None]
            return httpx.Response(200, json=[{"name": k} for k in gone])
        return httpx.Response(405)

    def _list(self, bucket: str, body: dict) -> httpx.Response:
        prefix = body["prefix"].strip("/")
        names: dict[str, bool] = {}  # name -> is a file
        for b, key in self.objects:
            if b == bucket and key.startswith(prefix + "/"):
                rest = key[len(prefix) + 1:].split("/")
                names[rest[0]] = names.get(rest[0], False) or len(rest) == 1
        items = [{"name": n, "id": str(uuid.uuid5(uuid.NAMESPACE_URL, n)) if is_file else None}
                 for n, is_file in sorted(names.items()) if n.startswith(body.get("search", ""))]
        return httpx.Response(200, json=items[body["offset"]:body["offset"] + body["limit"]])


@pytest.fixture
def fake_supabase(monkeypatch):
    fake = FakeSupabaseStorage()
    monkeypatch.setattr(objects, "_transport", fake.transport)
    return fake


# --------------------------------------------------------------------------- the driver

async def test_the_supabase_driver_against_the_fake(fake_supabase, monkeypatch) -> None:
    monkeypatch.setattr(objects, "LIST_PAGE", 2)  # so listing and deleting go over several pages
    store = SupabaseBackend(URL, KEY, "spidy-objects")
    keys = [f"voice/u1/p{i}/rec/r{j}.enc" for i in range(3) for j in range(3)] + ["voice/u1/consent/c.enc",
                                                                                  "voice/u2/consent/c.enc"]
    for k in keys:
        await store.put(k, b"sealed:" + k.encode())
    assert fake_supabase.buckets == {"spidy-objects": False}  # created once, private
    assert sum(1 for m, p in fake_supabase.calls if p == "/bucket") == 1
    assert await store.get(keys[0]) == b"sealed:" + keys[0].encode()
    assert await store.exists(keys[0]) and not await store.exists("voice/u1/p0/rec/nope.enc")
    with pytest.raises(ObjectNotFound):
        await store.get("voice/u1/p0/rec/nope.enc")

    await store.delete([keys[0]])
    assert not await store.exists(keys[0])
    await store.delete_prefix("voice/u1")  # walks the folders, page by page
    assert [k for _, k in fake_supabase.objects] == ["voice/u2/consent/c.enc"]

    # Headers: the key as `apikey`; as a bearer token only when it is a legacy JWT.
    sent = []
    monkeypatch.setattr(objects, "_transport", httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200, json={})))
    await SupabaseBackend(URL, "sb_secret_abc", "b").delete(["x"])
    await SupabaseBackend(URL, "eyJhbGciOi.fake.jwt", "b").delete(["x"])
    assert "authorization" not in sent[0].headers and sent[1].headers["authorization"] == "Bearer eyJhbGciOi.fake.jwt"


async def test_the_supabase_driver_fails_closed(fake_supabase) -> None:
    store = SupabaseBackend(URL, KEY, "spidy-objects")
    fake_supabase.buckets["spidy-objects"] = True  # someone made the bucket public
    with pytest.raises(ObjectStoreError, match="public"):
        await store.put("voice/u/consent/c.enc", b"x")
    fake_supabase.buckets["spidy-objects"] = False
    fake_supabase.fail_status = 500
    with pytest.raises(ObjectStoreError):
        await SupabaseBackend(URL, KEY, "spidy-objects").put("voice/u/consent/c.enc", b"x")
    fake_supabase.fail_status, fake_supabase.down = None, True
    with pytest.raises(ObjectStoreError, match="unreachable"):
        await store.get("voice/u/consent/c.enc")
    wrong = SupabaseBackend(URL, "another-key", "spidy-objects")
    fake_supabase.down = False
    with pytest.raises(ObjectStoreError, match="401"):
        await wrong.delete(["voice/u/consent/c.enc"])
    with pytest.raises(ValueError):
        SupabaseBackend("http://insecure.example", KEY, "b")
    with pytest.raises(ValueError):
        SupabaseBackend(URL, "", "b")


async def test_the_local_backend(tmp_path) -> None:
    store = LocalBackend(tmp_path / "objects")
    await store.put("voice/u/a/rec/1.enc", b"one")
    assert await store.get("voice/u/a/rec/1.enc") == b"one" and await store.exists("voice/u/a/rec/1.enc")
    with pytest.raises(ValueError):
        await store.put("../escape.enc", b"x")
    await store.delete_prefix("voice/u")
    assert not await store.exists("voice/u/a/rec/1.enc")


# --------------------------------------------------------------------------- personal voice on Supabase

@pytest.fixture
def voice_on_supabase(monkeypatch, fake_supabase):
    settings = get_settings()
    for name, value in (("voice_enabled", True), ("object_store", "supabase"), ("supabase_url", URL),
                        ("supabase_service_key", KEY), ("supabase_bucket", "spidy-objects"),
                        ("voice_store_dir", None)):
        monkeypatch.setattr(settings, name, value)
    return fake_supabase


async def test_voice_objects_live_encrypted_in_supabase(client, db_session, voice_on_supabase) -> None:
    fake = voice_on_supabase
    me = await _owner(client, "voice-supa@example.com")
    clip_body = consent_body()
    assert (await me.send("POST", f"{V}/consent", clip_body)).status_code == 201
    consent = (await db_session.scalars(select(VoiceConsentRecord))).one()
    user_id, consent_key = consent.user_id, consent.spoken_object_key
    stored = fake.objects[("spidy-objects", consent_key)]
    clip = base64.b64decode(clip_body["spoken"]["base64"])
    assert b"RIFF" not in stored and clip[44:200] not in stored  # ciphertext only
    assert await get_store().get(db_session, user_id, consent_key) == clip

    pid = (await me.send("POST", f"{V}/profiles", {"name": "Synthetic"})).json()["id"]
    added = await me.send("POST", f"{V}/profiles/{pid}/recordings", take("en-sta-01"))
    assert added.status_code == 201, added.text
    take_key = (await db_session.scalars(select(VoiceRecording))).one().object_key
    assert ("spidy-objects", take_key) in fake.objects

    # Withdrawal erases the takes in Supabase; the consent clip stays with its record.
    out = await me.send("DELETE", f"{V}/consent/voice_clone")
    assert out.json()["recordings_erased"] == 1
    assert ("spidy-objects", take_key) not in fake.objects and ("spidy-objects", consent_key) in fake.objects

    # Account erasure removes everything under the user's folder.
    await removal._erase_voice_objects([user_id])
    assert not [k for _, k in fake.objects if k.startswith(f"voice/{user_id}/")]


async def test_a_supabase_outage_changes_nothing(client, db_session, voice_on_supabase, monkeypatch) -> None:
    me = await _owner(client, "voice-supa-down@example.com")
    voice_on_supabase.down = True
    r = await me.send("POST", f"{V}/consent", consent_body())
    assert r.status_code == 503 and r.json()["code"] == "object_store_unavailable", r.text
    # The route never commits after a failed upload; a request's own session then closes, which
    # rolls the flushed record back. The tests share one session, so roll it back here as that would.
    await db_session.rollback()
    assert not (await db_session.scalars(select(VoiceConsentRecord))).all()  # the record was not kept

    monkeypatch.setattr(get_settings(), "supabase_service_key", None)  # half configured
    r = await me.send("POST", f"{V}/consent", consent_body())
    assert r.status_code == 503 and r.json()["code"] == "voice_store_unconfigured"
    with pytest.raises(ValueError):
        store_if_configured()


def test_the_store_follows_the_supabase_names(monkeypatch) -> None:
    """The dashboard's names work; Supabase is chosen only with both its URL and its key."""
    from app.core.config import Settings
    from app.core.objects import object_store_kind

    for name in ("SPIDY_OBJECT_STORE", "SPIDY_SUPABASE_URL", "SPIDY_SUPABASE_SERVICE_KEY", "SPIDY_SUPABASE_BUCKET",
                 "SUPABASE_URL", "SUPABASE_SECRET_KEY", "SUPABASE_S3_BUCKET_NAME"):
        monkeypatch.delenv(name, raising=False)
    assert object_store_kind(Settings(_env_file=None)) == "local"
    monkeypatch.setenv("SUPABASE_URL", URL)
    assert object_store_kind(Settings(_env_file=None)) == "local"  # no key: not half a store
    monkeypatch.setenv("SUPABASE_SECRET_KEY", KEY)
    monkeypatch.setenv("SUPABASE_S3_BUCKET_NAME", "my-bucket")
    s = Settings(_env_file=None)
    assert (object_store_kind(s), s.supabase_url, s.supabase_bucket) == ("supabase", URL, "my-bucket")
    monkeypatch.setenv("SPIDY_OBJECT_STORE", "local")  # an explicit choice wins
    assert object_store_kind(Settings(_env_file=None)) == "local"
