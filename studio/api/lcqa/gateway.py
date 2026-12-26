"""Model and Pi transports. Credentials never cross the Pi socket."""

import json
import re
import time

import httpx
import tiktoken

from . import db
from .config import ROLES, Delay, Pause


def settings():
    return db.get(
        "settings",
        {
            "providers": [],
            "models": [],
            "bindings": {},
            "search_kind": "brave",
            "search_url": "https://api.search.brave.com/res/v1/web/search",
        },
    )


def secret(val):
    return db.cipher().decrypt(val.encode()).decode() if val else ""


def provider(s, ident):
    p = next((x for x in s["providers"] if x["id"] == ident and x["enabled"]), None)
    if not p:
        raise Pause("服务商尚未配置或已停用")
    return p


def resolve(s, role, backup=False):
    binding = s["bindings"].get(role, {})
    mid = binding.get("backup" if backup else "model")
    m = next((x for x in s["models"] if x["id"] == mid), None)
    if not m:
        raise Pause("请先绑定模型 · " + role)
    return provider(s, m["provider"]), m, binding.get("effort")


def headers(p):
    return {"Authorization": "Bearer " + secret(p.get("key"))} if p.get("key") else {}


def tokens(text, encoding="cl100k_base"):
    return len(tiktoken.get_encoding(encoding).encode(text, disallowed_special=()))


def decode(text):
    s = text.strip()
    start = s.find("{")
    if start < 0:
        raise ValueError("模型未返回 JSON 对象")
    return json.JSONDecoder().raw_decode(s[start:])[0]


def preflight(plan):
    if plan["source"] == "demo":
        return
    s = settings()
    if plan["source"] == "web" and (
        not s.get("search_url")
        or (s.get("search_kind") == "brave" and not s.get("search_key"))
    ):
        raise Pause("请在设置中配置并测试网页搜索")
    for role in ROLES:
        if role == "parse" or (role == "search" and plan["source"] != "web"):
            continue
        if plan["stop"] == "collect" and role not in ["search", "audit"]:
            continue
        if plan["stop"] == "write" and role in ["exam", "review"]:
            continue
        if plan["stop"] == "judge" and role == "review":
            continue
        _, m, _ = resolve(s, role)
        if role in ["search", "writer"] and not m["tools"]:
            raise Pause(role + " 需要支持工具调用的模型")
        if (
            role in ["exam", "writer", "review"]
            and plan["rules"].get("length", "must") == "must"
            and m["window"] - m["reserve"] - 1024 < plan["minimum"]
        ):
            raise Pause("正文下限超过可用窗口 · " + role)
        if plan["budget"] and (m["input"] is None or m["output"] is None):
            raise Pause("设置预算后需补齐模型单价")


def check_running(c, batch):
    b = c.execute(
        "SELECT *,elapsed+extract(epoch from now()-started) AS seconds FROM batches WHERE id=%s FOR UPDATE",
        (batch,),
    ).fetchone()
    if not b or b["status"] != "running":
        raise Delay()
    if b["cfg"].get("minutes") and b["seconds"] >= b["cfg"]["minutes"] * 60:
        raise Pause("已达运行时长上限")
    return b


def reserve(
    batch, item, key, role, p, m, n, owner=None, attempt=1, backup=False, effort=None
):
    with db.tx() as c:
        c.execute("SELECT pg_advisory_xact_lock(76325)")
        b = check_running(c, batch) if batch else None
        if (
            owner
            and not c.execute(
                "SELECT 1 FROM items WHERE id=%s AND owner=%s AND lease>now()",
                (item, owner),
            ).fetchone()
        ):
            raise Delay()
        if b and role == "exam":
            identity = {
                "provider": p["id"],
                "model": m["name"],
                "protocol": p["protocol"],
                "reserve": m["reserve"],
                "effort": effort or None,
                "reasoning": m["reasoning"],
            }
            if b["exam_config"] and identity != b["exam_config"]:
                raise Pause("评测配置已变化，请恢复本批使用的模型和参数")
            if not b["exam_config"]:
                c.execute(
                    "UPDATE batches SET exam_config=%s WHERE id=%s",
                    (db.J(identity), batch),
                )
        cr = c.execute(
            "SELECT *,until_at>now() AS blocked,recovery>now() AS slow FROM circuits WHERE provider=%s",
            (p["id"],),
        ).fetchone()
        if cr and cr["blocked"]:
            raise Delay()
        cap = max(1, p["limit"] // 2) if cr and cr["slow"] else p["limit"]
        used = c.execute(
            "SELECT count(*) n FROM calls WHERE provider=%s AND status='running'",
            (p["id"],),
        ).fetchone()["n"]
        if used >= cap:
            return None
        price = m["input"] is not None and m["output"] is not None
        reserved = (n * m["input"] + m["reserve"] * m["output"]) / 1e6 if price else 0
        if b:
            cfg = b["cfg"]
            usage = c.execute(
                "SELECT count(*) n,coalesce(sum(coalesce(cost,reserved)),0) total FROM calls WHERE batch=%s",
                (batch,),
            ).fetchone()
            if cfg.get("max_calls") and usage["n"] >= cfg["max_calls"]:
                raise Pause("已达模型调用上限")
            if cfg.get("budget") and (
                not price or usage["total"] + reserved > cfg["budget"]
            ):
                raise Pause("剩余预算不足或模型未定价")
        return c.execute(
            "INSERT INTO calls(batch,item,key,role,provider,model,reserved,attempt,backup) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            (batch, item, key, role, p["id"], m["name"], reserved, attempt, backup),
        ).fetchone()["id"]


def request(p, m, effort, messages, tools):
    resp = p["protocol"] == "responses"
    params = {"model": m["name"]}
    if resp:
        items = []
        for a in messages:
            if a["role"] == "tool":
                items.append(
                    dict(
                        type="function_call_output",
                        call_id=a["tool_call_id"],
                        output=a["content"],
                    )
                )
            else:
                if a.get("content"):
                    items.append({"role": a["role"], "content": a["content"]})
                for t in a.get("tool_calls") or []:
                    items.append(
                        dict(type="function_call", call_id=t["id"], **t["function"])
                    )
        params.update(input=items, max_output_tokens=m["reserve"], store=False)
        if tools:
            params["tools"] = [dict(type="function", **t) for t in tools]
        if m["reasoning"] and effort:
            params["reasoning"] = {"effort": effort}
    else:
        params.update(messages=messages, max_tokens=m["reserve"])
        if tools:
            params["tools"] = [{"type": "function", "function": t} for t in tools]
        if m["reasoning"] and effort:
            params["reasoning_effort"] = effort
    url = p["url"].rstrip("/") + ("/responses" if resp else "/chat/completions")
    res = httpx.post(url, json=params, headers=headers(p), timeout=180)
    res.raise_for_status()
    data = res.json()
    usage = data.get("usage") or {}
    if resp:
        answer = {"role": "assistant", "content": ""}
        for part in data["output"]:
            if part["type"] == "message":
                answer["content"] += "".join(x.get("text", "") for x in part["content"])
            if part["type"] == "function_call":
                answer.setdefault("tool_calls", []).append(
                    {
                        "type": "function",
                        "id": part["call_id"],
                        "function": {
                            "name": part["name"],
                            "arguments": part["arguments"],
                        },
                    }
                )
    else:
        msg = data["choices"][0]["message"]
        answer = {
            k: v
            for k, v in msg.items()
            if k in ("content", "role", "tool_calls") and v is not None
        }
    if not answer.get("content") and not answer.get("tool_calls"):
        raise ValueError("模型回复为空")
    return (
        answer,
        usage.get("prompt_tokens", usage.get("input_tokens")),
        usage.get("completion_tokens", usage.get("output_tokens")),
    )


class Gateway:
    def __init__(self, batch=None, item=None, cfg=None, owner=None):
        self.owner = owner
        self.batch, self.item, self.cfg = batch, item, cfg or {}
        self.s = settings()

    def ask(self, role, key, messages, tools=None):
        key = key + ":" + db.digest([messages, tools])
        if self.item:
            prev = db.one(
                "SELECT result FROM calls WHERE item=%s AND key=%s AND status='ok' ORDER BY id DESC LIMIT 1",
                self.item,
                key,
            )
            if prev:
                return prev["result"]
        retries = self.cfg.get("retries", 0)
        fallback = self.s["bindings"].get(role, {}).get("backup") and role != "exam"
        last = "模型不可用"
        for backup in [False, True] if fallback else [False]:
            p, m, effort = resolve(self.s, role, backup)
            if role in ("writer", "search") and not m["tools"]:
                raise Pause("当前绑定的模型不支持工具调用")
            if self.item and role == "exam":
                prior = db.one(
                    "SELECT provider,model FROM calls WHERE item=%s AND role='exam' AND status='ok' LIMIT 1",
                    self.item,
                )
                if prior and (
                    prior["model"] != m["name"] or prior["provider"] != p["id"]
                ):
                    raise Pause("评测模型已变化，请恢复原模型 " + prior["model"])
            n = (
                tokens(json.dumps([messages, tools], ensure_ascii=False), m["encoding"])
                + 64
            )
            if n + m["reserve"] > m["window"]:
                raise Pause("模型窗口不足，请调整配置 · " + role)
            interrupted = 0
            if self.item:
                interrupted = db.one(
                    "SELECT count(*) n FROM calls WHERE item=%s AND key=%s AND provider=%s AND status='interrupted'",
                    self.item,
                    key,
                    p["id"],
                )["n"]
            for attempt in range(interrupted, retries + 1):
                try:
                    while not (
                        cid := reserve(
                            self.batch,
                            self.item,
                            key,
                            role,
                            p,
                            m,
                            n,
                            self.owner,
                            attempt + 1,
                            backup,
                            effort,
                        )
                    ):
                        time.sleep(0.3)
                except Delay:
                    if fallback and not backup:
                        break
                    raise
                try:
                    answer, inp, out = request(p, m, effort, messages, tools)
                    cost = (
                        (inp * m["input"] + out * m["output"]) / 1e6
                        if None not in (inp, out, m["input"], m["output"])
                        else None
                    )
                except Exception as exc:
                    resp = getattr(exc, "response", None)
                    code = resp.status_code if resp is not None else 0
                    fatal = code in (401, 402, 403) or (
                        resp is not None
                        and re.search(
                            "insufficient_quota|billing_hard_limit", resp.text
                        )
                    )
                    last = f"{p['name']} / {role} · " + (
                        f"HTTP {code}" if code else type(exc).__name__
                    )
                    db.run(
                        "UPDATE calls SET ended=now(),status='error',error=%s WHERE id=%s",
                        last,
                        cid,
                    )
                    if code == 429:
                        db.run(
                            "INSERT INTO circuits(provider,recovery) VALUES(%s,now()+interval '90 seconds') ON CONFLICT(provider) DO UPDATE SET recovery=excluded.recovery",
                            p["id"],
                        )
                    if fatal or code in (400, 404, 422):
                        if fallback and not backup:
                            break
                        raise Pause(last + "，请检查密钥、额度或模型配置")
                    if attempt < retries:
                        time.sleep(min(15, 2**attempt))
                        continue
                    if not code or code >= 429:
                        cr = db.one(
                            """INSERT INTO circuits(provider,failures) VALUES(%s,1)
                          ON CONFLICT(provider) DO UPDATE SET failures=circuits.failures+1,
                          until_at=CASE WHEN circuits.failures>=1 THEN now()+interval '60 seconds' END RETURNING failures""",
                            p["id"],
                        )
                        if cr["failures"] >= 4 and not (fallback and not backup):
                            raise Pause(last + "，连续故障，请检查服务商")
                        if cr["failures"] >= 2 and not (fallback and not backup):
                            raise Delay()
                    break
                db.run(
                    "UPDATE calls SET status='ok',ended=now(),result=%s,input=%s,output=%s,cost=%s WHERE id=%s",
                    db.J(answer),
                    inp,
                    out,
                    cost,
                    cid,
                )
                db.run(
                    "UPDATE circuits SET failures=0,until_at=NULL WHERE provider=%s",
                    p["id"],
                )
                return answer
        raise RuntimeError(last)

    def text(self, role, key, system, user):
        msg = self.ask(
            role,
            key,
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        return msg["content"].strip()

    def structured(self, role, key, system, value):
        return decode(
            self.text(
                role,
                key,
                system + " 仅输出 JSON 对象。",
                json.dumps(value, ensure_ascii=False),
            )
        )

    def agent(self, role, key, system, prompt, name, description, tool):
        from . import agent

        _, m, _ = resolve(self.s, role)
        return decode(
            agent.run(
                self.ask,
                m["window"],
                role,
                key,
                system,
                prompt,
                name,
                description,
                tool,
            )
        )
