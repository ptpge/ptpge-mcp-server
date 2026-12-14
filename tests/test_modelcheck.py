"""The models the server asks for: one place for the names, and a check that they answer (0.52.0)."""
import asyncio

from ptpge_mcp import modelcheck as mc


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _fresh(monkeypatch, key="k"):
    mc._cache.update(at=0.0, result=None)
    for env, _ in mc.MODELS.values():
        monkeypatch.delenv(env, raising=False)
    if key:
        monkeypatch.setenv("ANTHROPIC_API_KEY", key)
    else:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def test_the_server_setting_wins_over_the_default(monkeypatch):
    _fresh(monkeypatch)
    assert mc.model("chat") == mc.MODELS["chat"][1]
    monkeypatch.setenv("PTPGE_CHAT_MODEL", " another-model ")
    assert mc.model("chat") == "another-model"


def test_a_retired_model_is_gone_and_the_report_is_not_ok(monkeypatch):
    _fresh(monkeypatch)
    async def ask(name, key):
        return 404 if name == mc.model("chat") else 200
    r = _run(mc.report(ask=ask))
    assert r["ok"] is False
    assert {m["use"]: m["status"] for m in r["models"]} == {"chat": "gone", "vision": "ok", "agent": "ok"}


def test_a_busy_provider_says_nothing_about_the_model_and_is_asked_again(monkeypatch):
    _fresh(monkeypatch)
    calls = []
    async def ask(name, key):
        calls.append(name); return 529
    r = _run(mc.report(ask=ask))
    assert r["ok"] is True and all(m["status"] == "unchecked" for m in r["models"])
    _run(mc.report(ask=ask))
    assert len(calls) == 6            # not kept: three models, asked twice


def test_a_complete_answer_is_kept_so_the_address_can_be_open(monkeypatch):
    _fresh(monkeypatch)
    calls = []
    async def ask(name, key):
        calls.append(name); return 200
    _run(mc.report(ask=ask)); _run(mc.report(ask=ask))
    assert len(calls) == 3
    assert len(_run(mc.report(ask=ask, now=lambda: mc._cache["at"] + mc.TTL + 1))["models"]) == 3 and len(calls) == 6


def test_two_uses_of_one_model_cost_one_question(monkeypatch):
    _fresh(monkeypatch)
    monkeypatch.setenv("PTPGE_CHAT_MODEL", "same"); monkeypatch.setenv("PTPGE_VISION_MODEL", "same")
    calls = []
    async def ask(name, key):
        calls.append(name); return 200
    _run(mc.report(ask=ask))
    assert sorted(calls) == sorted(["same", mc.model("agent")])


def test_without_a_key_nothing_is_asked(monkeypatch):
    _fresh(monkeypatch, key="")
    async def ask(name, key):
        raise AssertionError("asked without a key")
    r = _run(mc.report(ask=ask))
    assert r["configured"] is False and r["ok"] is True


def test_no_model_name_is_written_outside_modelcheck():
    import pathlib, re
    root = pathlib.Path(mc.__file__).parent
    for f in ("server.py", "agent.py"):
        src = (root / f).read_text(encoding="utf-8")
        assert not re.search(r'"claude-[a-z0-9.-]+"', src), f


def test_the_address_answers_and_is_open(monkeypatch):
    _fresh(monkeypatch, key="")
    from starlette.testclient import TestClient
    from ptpge_mcp.server import build_app
    r = TestClient(build_app()).get("/models.json")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    j = r.json()
    assert j["configured"] is False and [m["use"] for m in j["models"]] == ["chat", "vision", "agent"]
