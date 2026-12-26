"""Run in a unique temporary schema on an explicitly selected test database."""

import io
import json
import os
import zipfile

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

URL = os.getenv("LCQA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="LCQA_TEST_DATABASE_URL required")


@pytest.fixture
def env(tmp_path, monkeypatch):
    import secrets

    schema = "test_" + secrets.token_hex(8)
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    from lcqa import db, main, worker

    monkeypatch.setattr(main, "PASSWORD", "")
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(worker.replay.time, "sleep", lambda n: None)
    with psycopg.connect(URL, autocommit=True) as con:
        con.execute("CREATE SCHEMA " + schema)
        pool = db.ConnectionPool(
            make_conninfo(URL, options="-csearch_path=" + schema),
            kwargs={"row_factory": db.dict_row},
            open=False,
        )
        monkeypatch.setattr(db, "pool", pool)
        db.cipher.cache_clear()
        try:
            with TestClient(main.app, headers={"X-LCQA": "web"}) as c:
                yield c, worker, db
        finally:
            pool.close()
            con.execute("DROP SCHEMA " + schema + " CASCADE")
            db.cipher.cache_clear()


def start(c, **kwargs):
    response = c.post(
        "/api/batches",
        json={"title": "test", "area": "轨道", "source": "demo", "target": 4} | kwargs,
    )
    assert response.is_success, response.text
    return response.json()["id"]


def drain(w):
    for _ in range(100):
        task = w.claim()
        if not task:
            return
        w.process(*task)
    pytest.fail("did not reach steady state")


@pytest.mark.parametrize("refill,count", [(False, 2), (True, 4)])
def test_stage_and_export(env, refill, count):
    c, w, _db = env
    bid = start(c, stop="collect")
    drain(w)
    assert c.get("/api/batches").json()[0]["counts"] == {"held_collect": 4}
    for k in ["write", "judge", "done"]:
        r = c.post(
            f"/api/batches/{bid}/resume",
            json={"stop": k, "refill": refill, "target": 4},
        )
        assert r.is_success, r.text
        drain(w)
    b = c.get("/api/batches").json()[0]
    assert (
        b["status"] == "completed"
        and b["counts"]["done"] == count
        and b["counts"]["disputed"] == 1
    )
    items = [
        json.loads(x) for x in c.get("/api/export/jsonl?batch=" + bid).text.splitlines()
    ]
    archive = zipfile.ZipFile(io.BytesIO(c.get("/api/export/zip?batch=" + bid).content))
    assert archive.testzip() is None
    ids = [x["id"] for x in items]
    assert (
        len(set(ids)) == count
        and ids == json.loads(archive.read("manifest.json"))["samples"]
    )
    for x in items:
        assert json.loads(archive.read(x["id"] + "/sample.json")) == x
        assert len(json.loads(archive.read(x["id"] + "/inspection.json"))["runs"]) == 8
        assert all(
            x["context"][i:j] == e for (i, j), e in zip(x["spans"], x["evidence"])
        )
    assert c.post("/api/items/" + ids[0] + "/revoke", json={}).is_success
    assert c.get("/api/export/jsonl?ids=" + ids[0]).status_code == 409


def test_pause_limits_and_leases(env):
    c, w, db = env
    a = start(c, target=1)
    b = start(c, target=3, max_packs=1, priority=3)
    one = w.claim()
    two = w.claim()
    assert {one[0]["batch"], two[0]["batch"]} == {a, b}
    assert w.claim() is None
    db.run(
        "UPDATE items SET lease=now()-interval '2 seconds' WHERE id=%s", one[0]["id"]
    )
    resumed = w.claim()
    assert resumed[0]["id"] == one[0]["id"] and resumed[0]["owner"] != one[0]["owner"]
    w.process(*one)
    assert (
        db.one("SELECT stage FROM items WHERE id=%s", one[0]["id"])["stage"]
        == "collect"
    )
    w.process(*resumed)
    w.process(*two)
    assert c.post("/api/batches/" + a + "/pause", json={}).is_success
    drain(w)
    assert all(x["status"] == "paused" for x in c.get("/api/batches").json())
    assert c.post("/api/batches/" + a + "/resume", json={}).is_success
    drain(w)
    assert db.one("SELECT status FROM batches WHERE id=%s", a)["status"] == "completed"


def test_login(env, monkeypatch):
    c, _w, _db = env
    from lcqa import main

    monkeypatch.setattr(main, "PASSWORD", "密码")
    assert c.get("/api/settings").status_code == 401
    assert c.post("/api/login", json={"password": "密码"}).is_success
    assert c.get("/api/settings").is_success
    c.post("/api/logout", json={})
    assert c.get("/api/settings").status_code == 401


def configure(c):
    from lcqa.config import ROLES

    secret = "private-test-key"
    data = {
        "providers": [
            dict(id="p", name="p", url="http://mock/v1", limit=1, key=secret)
        ],
        "models": [dict(id="m", name="model", provider="p", input=1, output=2)],
        "bindings": {role: {"model": "m"} for role in ROLES},
        "search_kind": "searxng",
        "search_url": "http://mock/search",
    }
    r = c.put("/api/settings", json=data)
    assert (
        r.is_success and secret not in r.text and r.json()["providers"][0]["configured"]
    )
    assert c.put("/api/settings", json=r.json()).json()["providers"][0]["configured"]


@pytest.mark.skipif(not os.getenv("AGENT_URL"), reason="running Pi service required")
@pytest.mark.parametrize("web", [False, True])
def test_toolchain(env, monkeypatch, web):
    c, w, _db = env
    import httpx
    from lcqa import materials

    configure(c)
    raw = ("甲记录 12。" + "这是稳定的观测记录。" * 40 + "乙记录 45。").encode()
    url = "https://allowed.example/1"
    if web:

        def get(endpoint, **kwargs):
            assert endpoint == "http://mock/search"
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"title": "轨道", "url": url},
                        {"url": "https://blocked.example"},
                    ]
                },
                request=httpx.Request("GET", endpoint),
            )

        monkeypatch.setattr(httpx, "get", get)
        monkeypatch.setattr(materials, "download", lambda u, cfg: (raw, "txt", u))
        opts = dict(source="web", allow="allowed.example")
    else:
        mid = c.post(
            "/api/materials", files={"file": ("a.txt", raw)}, data={"license": "yes"}
        ).json()["id"]
        assert (
            c.post("/api/materials", files={"file": ("b.txt", raw)}).json()["id"] == mid
        )
        opts = dict(source="local", docs=[mid])
    answers = []

    def post(endpoint, json, headers, **kwargs):
        assert (
            endpoint == "http://mock/v1/chat/completions"
            and headers["Authorization"] == "Bearer private-test-key"
        )
        msg = json["messages"]
        sys = msg[0]["content"]
        content = {}
        response = {"role": "assistant"}
        if json.get("tools"):
            name = json["tools"][0]["function"]["name"]
            if not any(x["role"] == "tool" for x in msg):
                response["tool_calls"] = [
                    dict(
                        type="function",
                        id="tool",
                        function=dict(name=name, arguments='{"query":"甲记录"}'),
                    )
                ]
            elif name == "search":
                assert "blocked" not in msg[-1]["content"]
                content = {"urls": [url]}
            else:
                assert "found" in msg[-1]["content"]
                content = dict(
                    question="合计？",
                    answer="57",
                    evidence=["甲记录 12", "乙记录 45"],
                    reason="相加",
                )
        elif "核查材料" in sys:
            content = dict(relevant=True, license=True, complete=True)
        elif "检查题目" in sys:
            content = dict(valid=True)
        elif "独立回答" in sys:
            assert len(msg) == 2 and "57" not in msg[-1]["content"]
            answers.append(1)
            content = "57" if len(answers) in [1, 11] else "0"
        elif "要点" in sys:
            content = dict(correct='"answer": "57"}' in msg[-1]["content"])
        else:
            raise AssertionError(sys)
        if content:
            response["content"] = (
                content
                if isinstance(content, str)
                else dumps(content, ensure_ascii=False)
            )
        return httpx.Response(
            200,
            request=httpx.Request("POST", endpoint),
            json=dict(
                choices=[dict(message=response)],
                usage=dict(prompt_tokens=100, completion_tokens=20),
            ),
        )

    dumps = json.dumps
    monkeypatch.setattr(httpx, "post", post)
    bid = start(c, **opts, minimum=10, mode="fixed", target=1, retries=0, max_calls=40)
    drain(w)
    batch = c.get("/api/batches").json()[0]
    assert batch["counts"] == {"done": 1}, c.get("/api/items?batch=" + bid).json()
    assert batch["spent"] == pytest.approx(batch["calls"] * 0.00014)
    assert len(answers) == 11
    assert b"private-test-key" not in c.get("/api/export/zip?batch=" + bid).content


def test_recover_eighth(env, monkeypatch):
    c, w, db = env
    from lcqa import gateway

    configure(c)
    bid = start(c, target=1)
    i, cfg = w.claim()
    db.run(
        "UPDATE items SET stage='judge',payload=%s WHERE id=%s",
        db.J({"gold": {"question": "问", "answer": "答", "options": []}}),
        i["id"],
    )
    i = db.one("SELECT * FROM items WHERE id=%s", i["id"])
    cfg["source"] = "local"
    attempts = []

    def ask(*args):
        if args[3][0]["content"].startswith("根据"):
            attempts.append(1)
            if len(attempts) == 8:
                raise SystemExit()
            return dict(role="assistant", content="a"), 1, 1
        return dict(role="assistant", content='{"correct":true}'), 1, 1

    monkeypatch.setattr(gateway, "request", ask)
    with pytest.raises(SystemExit):
        w.process(i, cfg)
    db.run("UPDATE items SET lease=now()-interval '1 minute' WHERE batch=%s", bid)
    resumed, _ = w.claim()
    w.process(resumed, cfg)
    assert len(attempts) == 9
    assert db.one("SELECT stage FROM items WHERE id=%s", i["id"])["stage"] == "rejected"
    assert db.one("SELECT count(*) n FROM calls WHERE status='interrupted'")["n"] == 1
    assert db.one("SELECT count(*) n FROM calls WHERE status='ok'")["n"] == 16


def test_caps_and_retries(env, monkeypatch):
    c, _w, db = env
    from lcqa import gateway
    from lcqa.config import Pause

    configure(c)
    a = start(c, target=1)
    b = start(c, target=1, max_calls=1)
    p, m, _ = gateway.resolve(gateway.settings(), "exam")
    cid = gateway.reserve(a, "a", "a", "exam", p, m, 20)
    assert cid and gateway.reserve(b, "b", "b", "exam", p, m, 20) is None
    db.run("UPDATE calls SET status='error' WHERE id=%s", cid)
    assert gateway.reserve(b, "b", "b", "exam", p, m, 20)
    db.run("UPDATE calls SET status='error' WHERE batch=%s", b)
    with pytest.raises(Pause):
        gateway.reserve(b, "b", "c", "exam", p, m, 20)
    calls = []

    def timeout(*args):
        calls.append(1)
        raise TimeoutError()

    monkeypatch.setattr(gateway, "request", timeout)
    with pytest.raises(RuntimeError):
        gateway.Gateway(a, "a", {"retries": 3}).text("exam", "new", "s", "q")
    assert len(calls) == 4


def test_no_material_and_budget(env, monkeypatch):
    c, w, _db = env
    from lcqa import gateway, materials
    from lcqa.config import Pause

    configure(c)
    bid = start(c, source="web", budget=0.00001)
    p, m, _ = gateway.resolve(gateway.settings(), "writer")
    with pytest.raises(Pause):
        gateway.reserve(bid, "i", "a", "writer", p, m, 20)
    monkeypatch.setattr(materials, "discover", lambda *a: [])
    drain(w)
    b = c.get("/api/batches").json()[0]
    assert b["status"] == "paused" and b["empty_rounds"] == 3
    assert not materials.allowed(
        "https://sub.blocked.example", {"allow": "example", "deny": "blocked.example"}
    )
    assert not materials.allowed("https://badexample", {"allow": "example", "deny": ""})


def test_backup_and_window(env, monkeypatch):
    c, _, db = env
    from lcqa import gateway
    from lcqa.config import Pause

    configure(c)
    cfg = c.get("/api/settings").json()
    cfg["models"].append({**cfg["models"][0], "id": "backup", "name": "alt"})
    cfg["bindings"]["judge"]["backup"] = "backup"
    assert c.put("/api/settings", json=cfg).is_success
    bid = start(c)

    def request(p, m, *args):
        if m["id"] == "m":
            raise TimeoutError()
        return {"content": "yes"}, 10, 20

    monkeypatch.setattr(gateway, "request", request)
    g = gateway.Gateway(bid, "item", {"retries": 0})
    assert g.text("judge", "key", "s", "q") == "yes"
    assert [x["backup"] for x in c.get("/api/calls").json()] == [True, False]
    g.s["models"][0]["window"] = 120
    with pytest.raises(Pause, match="窗口不足"):
        g.text("writer", "other", "s", "q")
    assert db.one("select count(*) n from calls")["n"] == 2


def test_responses_tools(env, monkeypatch):
    import httpx
    from lcqa import gateway

    c, _, _ = env
    configure(c)
    p, m, _ = gateway.resolve(gateway.settings(), "writer")
    p["protocol"] = "responses"

    def respond(url, json, **kwargs):
        assert url.endswith("/responses") and not json["store"]
        if json["input"][-1].get("type") == "function_call_output":
            assert json["input"][-1]["call_id"] == "id"
            output = [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": "done"}],
                }
            ]
        else:
            assert json["tools"][0]["name"] == "find"
            output = [
                {
                    "type": "function_call",
                    "call_id": "id",
                    "name": "find",
                    "arguments": "{}",
                }
            ]
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"output": output, "usage": {"input_tokens": 20, "output_tokens": 5}},
        )

    monkeypatch.setattr(httpx, "post", respond)
    messages = [{"role": "user", "content": "q"}]
    result, inp, out = gateway.request(p, m, None, messages, [{"name": "find"}])
    assert (inp, out) == (20, 5)
    messages.extend(
        [result, {"role": "tool", "tool_call_id": "id", "content": "found"}]
    )
    assert gateway.request(p, m, None, messages, None)[0]["content"] == "done"


def test_continuous_and_repeated_submit(env):
    c, w, db = env
    body = dict(area="a", title="test", source="demo", target=2)
    for _ in range(2):
        r = c.post(
            "/api/batches", json=body, headers={"Idempotency-Key": "1234567890a"}
        )
        assert r.is_success
    assert len(c.get("/api/batches").json()) == 1
    db.run(
        "UPDATE batches SET cfg=cfg || %s", db.J({"mode": "continuous", "max_packs": 3})
    )
    drain(w)
    b = c.get("/api/batches").json()[0]
    assert b["next_round"] == 3 and b["status"] == "paused"
    assert c.post("/api/batches/" + b["id"] + "/cancel", json={}).is_success
    assert not w.claim()
