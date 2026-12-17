"""0.53.5: /learning opens with the dashboard's login (the passwd files cPanel Directory Privacy writes).
Root users read and curate; association users read; anyone else meets the door. The keys still work."""
import pytest
from starlette.testclient import TestClient

from ptpge_mcp.htpasswd import apr1
from ptpge_mcp.server import build_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    ed, rd = tmp_path / "root.passwd", tmp_path / "association.passwd"
    ed.write_text("editor:" + apr1("ed-pass", "abcdefgh") + "\n")
    rd.write_text("board:" + apr1("bd-pass", "hgfedcba") + "\n")
    monkeypatch.setenv("PTPGE_LEARNING_HTPASSWD_EDITOR", str(ed))
    monkeypatch.setenv("PTPGE_LEARNING_HTPASSWD_READERS", str(rd))
    monkeypatch.setenv("PTPGE_LEARNING_KEY", "the-key")
    monkeypatch.setenv("PTPGE_LEARNING_KEY_READONLY", "the-read-key")
    monkeypatch.setenv("PTPGE_LEARNING_FILE", str(tmp_path / "learning.json"))
    for v in ("PTPGE_MCP_HTPASSWD",):
        monkeypatch.delenv(v, raising=False)
    return TestClient(build_app())


def test_no_login_meets_the_door_and_is_asked(client):
    r = client.get("/learning")
    assert r.status_code == 401 and "Basic" in r.headers["www-authenticate"]
    assert "Locked" in r.text and "FOUND NOTHING" not in r.text


def test_wrong_password_and_unknown_user_are_refused(client):
    for auth in (("editor", "nope"), ("nobody", "ed-pass"), ("board", "ed-pass")):
        assert client.get("/learning", auth=auth).status_code == 401, auth


def test_editor_reads_and_curates_without_a_key(client):
    r = client.get("/learning", auth=("editor", "ed-pass"))
    assert r.status_code == 200 and "const LOGIN = true" in r.text and "view-only" not in r.text
    r = client.post("/learning/curate", json={"phrase": "t-shirt"}, auth=("editor", "ed-pass"))
    assert r.status_code == 200


def test_board_reads_and_cannot_curate(client):
    r = client.get("/learning", auth=("board", "bd-pass"))
    assert r.status_code == 200 and "view-only" in r.text and "const LOGIN" not in r.text
    assert client.post("/learning/curate", json={"phrase": "t-shirt"}, auth=("board", "bd-pass")).status_code == 401
    assert client.post("/learning/gloss", json={"phrase": "t-shirt"}, auth=("board", "bd-pass")).status_code == 401


def test_the_keys_still_work(client):
    r = client.get("/learning?key=the-key")
    assert r.status_code == 200 and "const LOGIN = false" in r.text
    assert "view-only" in client.get("/learning?key=the-read-key").text
    assert client.post("/learning/curate", json={"phrase": "x"}, headers={"x-learning-key": "the-key"}).status_code == 200
    assert client.post("/learning/curate", json={"phrase": "x"}, headers={"x-learning-key": "bad"}).status_code == 401


def test_a_user_removed_from_the_file_is_out_at_once(client, tmp_path):
    import os, time
    assert client.get("/learning", auth=("board", "bd-pass")).status_code == 200
    p = tmp_path / "association.passwd"
    p.write_text("")
    os.utime(p, (time.time() + 5, time.time() + 5))
    assert client.get("/learning", auth=("board", "bd-pass")).status_code == 401


def test_nothing_configured_is_not_there(client, monkeypatch):
    for v in ("PTPGE_LEARNING_HTPASSWD_EDITOR", "PTPGE_LEARNING_HTPASSWD_READERS", "PTPGE_LEARNING_KEY"):
        monkeypatch.delenv(v)
    assert client.get("/learning").status_code == 404
