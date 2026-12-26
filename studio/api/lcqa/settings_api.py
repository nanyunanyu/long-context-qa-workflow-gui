import httpx
from fastapi import APIRouter, HTTPException

from . import db, gateway, materials
from .config import Settings

router = APIRouter()


@router.get("/settings")
def public():
    s = gateway.settings()
    for p in s["providers"]:
        p["configured"] = bool(p.pop("key", None))
    s["search_configured"] = bool(s.pop("search_key", None))
    return s


@router.put("/settings")
def save(config: Settings):
    s = config.model_dump()
    old = gateway.settings()
    for p in s["providers"]:
        prev = next(
            (
                x
                for x in old["providers"]
                if x["id"] == p["id"] and x["url"] == p["url"]
            ),
            {},
        )
        if not p["url"].startswith(("http://", "https://")):
            raise HTTPException(422, "请填写完整 API 地址")
        p["key"] = (
            db.cipher().encrypt(p["key"].encode()).decode()
            if p["key"]
            else prev.get("key", "")
        )
    if s["search_key"]:
        s["search_key"] = db.cipher().encrypt(s["search_key"].encode()).decode()
    elif old.get("search_url") == s["search_url"]:
        s["search_key"] = old.get("search_key", "")
    for model in s["models"]:
        if model["reserve"] >= model["window"]:
            raise HTTPException(422, "输出预留超过模型窗口")
    db.put("settings", s)
    return public()


@router.post("/catalog/{pid}")
def catalog(pid: str):
    p = gateway.provider(gateway.settings(), pid)
    r = httpx.get(
        p["url"].rstrip("/") + "/models", headers=gateway.headers(p), timeout=25
    )
    r.raise_for_status()
    return [m["id"] for m in r.json()["data"]]


@router.post("/test/{role}")
def test(role: str):
    if role == "web":
        data = materials.search(gateway.settings(), "open data science reports")
        return {"text": f"检索成功 · {len(data)} 个结果"}
    g = gateway.Gateway()
    if role in ["search", "writer"]:
        invoked = []

        def echo(x):
            invoked.append(x)
            return x

        ans = g.agent(
            role,
            "test",
            'Call echo with query OK then return JSON {"ok":true}.',
            "test",
            "echo",
            "Echo query",
            echo,
        )
        if not invoked or ans.get("ok") is not True:
            raise ValueError("模型未通过工具调用验证")
        return {"text": "工具调用成功"}
    return {"text": g.text(role, "test", "仅回答 OK。", "连接测试")[:100]}


@router.post("/parse")
def parse(data: dict):
    return gateway.Gateway().structured(
        "parse",
        "parse",
        "将要求解析为批次配置。只填用户明确要求的字段。title 标题、area 领域、target 数字、minimum 最少 token 数、lang 语言、mode 为 target/fixed/continuous、kind 为 short/choice/auto、budget 元、prefer 优先网站、allow 限定网站、deny 排除网站、since 和 until 为 YYYY-MM-DD。",
        str(data["text"])[:4000],
    )
