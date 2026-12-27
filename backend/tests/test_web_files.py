"""The web app's files: compressed when the browser accepts it, and cached only when the name carries a hash."""

import gzip

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.web_files import WebFiles

HASHED = "/_expo/static/js/web/entry-" + "a" * 32 + ".js"
SCRIPT = b"const spidy = 1;\n" * 500


@pytest.fixture
def client(tmp_path):
    script = tmp_path / HASHED[1:]
    script.parent.mkdir(parents=True)
    script.write_bytes(SCRIPT)
    (tmp_path / "index.html").write_text("<html>SPIDY web</html>")
    app = FastAPI()
    app.mount("/", WebFiles(directory=tmp_path, html=True))
    return TestClient(app)


def test_script_is_compressed_and_kept_by_the_browser(client):
    with client.stream("GET", HASHED, headers={"Accept-Encoding": "gzip, br"}) as r:
        raw = b"".join(r.iter_raw())
    assert r.headers["content-encoding"] == "gzip" and int(r.headers["content-length"]) == len(raw) < len(SCRIPT)
    assert gzip.decompress(raw) == SCRIPT
    assert "immutable" in r.headers["cache-control"] and r.headers["vary"] == "Accept-Encoding"
    assert "javascript" in r.headers["content-type"]


@pytest.mark.parametrize("accept", ["identity", "gzip;q=0"])
def test_a_browser_without_gzip_gets_the_plain_file(client, accept):
    r = client.get(HASHED, headers={"Accept-Encoding": accept})
    assert "content-encoding" not in r.headers and r.content == SCRIPT and r.headers["vary"] == "Accept-Encoding"


def test_a_part_of_a_file_is_never_compressed(client):
    r = client.get(HASHED, headers={"Accept-Encoding": "gzip", "Range": "bytes=0-4"})
    assert r.status_code == 206 and r.content == SCRIPT[:5] and "content-encoding" not in r.headers


def test_the_page_is_checked_each_time_so_a_new_deploy_shows(client):
    first = client.get("/")
    assert "SPIDY web" in first.text and first.headers["cache-control"] == "no-cache"
    again = client.get("/", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and again.headers["cache-control"] == "no-cache"


def test_a_missing_file_is_not_cached(client):
    r = client.get("/_expo/static/js/web/gone-" + "b" * 32 + ".js")
    assert r.status_code == 404 and "cache-control" not in r.headers
