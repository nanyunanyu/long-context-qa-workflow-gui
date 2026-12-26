import asyncio
import json
import re
import time

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from . import db, exports, gateway, materials
from .config import POINTS, Plan
from .scheduler import freeze
from .settings_api import router as settings_router

router = APIRouter(prefix="/api")

router.include_router(settings_router)


@router.get("/prefs")
def prefs():
    return db.get("prefs", {"templates": [], "draft": None})


@router.put("/prefs")
def saveprefs(data: dict):
    db.put("prefs", data)
    return {"ok": True}


@router.post("/materials")
def upload(file: UploadFile, license: str = Form("")):
    name = file.filename or "upload.txt"
    try:
        mid = materials.save(
            file.file.read(materials.MAX + 1),
            name,
            name.split(".")[-1].lower(),
            meta={"license": license, "origin": "local"},
        )
    except Exception as e:
        raise HTTPException(
            422, str(e)[:160] if isinstance(e, ValueError) else "无法解析此文件"
        )
    return {"id": mid}


@router.get("/materials")
def library():
    return db.query(
        "SELECT id,name,url,tokens,meta,created FROM materials ORDER BY created DESC"
    )


@router.get("/materials/{mid}")
def material(mid: str, raw: bool = False):
    row = db.one("SELECT * FROM materials WHERE id=%s", mid)
    if not row:
        raise HTTPException(404)
    if raw:
        return FileResponse(
            db.DATA / "originals" / row["raw"],
            filename=row["raw"],
            media_type="application/octet-stream",
        )
    row["batches"] = db.query(
        "SELECT DISTINCT b.id,b.title FROM batches b JOIN items i ON b.id=i.batch WHERE %s=ANY(i.docs)",
        mid,
    )
    return row


@router.post("/batches")
def start(plan: Plan, request: Request):
    cfg = plan.model_dump()
    gateway.preflight(cfg)
    if plan.source == "demo" and (plan.mode == "continuous" or plan.target > 100):
        raise HTTPException(422, "离线回放仅用于 1–100 条的有限批次")
    if plan.source == "local":
        docs = db.resources(plan.docs)
        if any(m["meta"].get("demo") for m in docs) or len(docs) != len(set(plan.docs)):
            raise HTTPException(422, "材料不存在")
    bid = request.headers.get("Idempotency-Key") or db.uid()
    if not re.fullmatch("[a-zA-Z0-9-]{10,60}", bid):
        raise HTTPException(422)
    if db.run(
        """INSERT INTO batches(id,title,cfg,priority,served)
         VALUES(%s,%s,%s,%s,coalesce((SELECT min(served) FROM batches WHERE status='running'),0)) ON CONFLICT DO NOTHING""",
        bid,
        plan.title,
        db.J(cfg),
        plan.priority,
    ):
        db.event(bid, "批次已启动 · " + plan.area)
    return {"id": bid}


@router.post("/batches/{bid}/{action}")
def change(bid: str, action: str, data: dict):
    with db.tx() as c:
        row = c.execute(
            "SELECT * FROM batches WHERE id=%s FOR UPDATE", (bid,)
        ).fetchone()
        if not row:
            raise HTTPException(404)
        status = row["status"]
        cfg = row["cfg"]
        if action == "priority":
            c.execute(
                "UPDATE batches SET priority=%s WHERE id=%s",
                (max(1, min(3, int(data["value"]))), bid),
            )
        elif action == "pause" and status == "running":
            freeze(c, bid, "paused", "用户暂停")
        elif action == "cancel" and status in ["running", "paused", "staged"]:
            freeze(c, bid, "cancelled", "用户已停止")
            c.execute(
                "UPDATE items SET stage='cancelled',owner=NULL,lease=NULL WHERE batch=%s AND stage=ANY(%s)",
                (bid, ["collect", "audit", "write", "judge", "review", "ablate"]),
            )
        elif action == "resume" and status in ["paused", "staged"]:
            only = row["no_refill"]
            if status == "staged":
                stop = data.get("stop", "done")
                if POINTS.get(stop, 0) <= POINTS[cfg["stop"]]:
                    raise HTTPException(422, "请选择更后的停止点")
                only = not data.get("refill")
                cfg["stop"] = stop
                if not only:
                    cfg.update(mode="target", target=int(data["target"]))
                    count = c.execute(
                        "SELECT count(*) n FROM items WHERE batch=%s AND stage LIKE 'held_%%'",
                        (bid,),
                    ).fetchone()["n"]
                    if cfg["target"] < count:
                        raise HTTPException(422, "目标不能少于已有候选数量")
                c.execute(
                    """UPDATE items SET stage=payload->>'next',payload=payload-'next',lease=NULL
                   WHERE batch=%s AND stage LIKE 'held_%%'""",
                    (bid,),
                )
            for key in (
                "max_packs",
                "max_calls",
                "budget",
                "minutes",
                "allow",
                "prefer",
                "deny",
                "docs",
            ):
                if key in data:
                    cfg[key] = data[key]
            cfg = Plan(**cfg).model_dump()
            gateway.preflight(cfg)
            if cfg["source"] == "local" and any(
                m["meta"].get("demo") for m in db.resources(cfg["docs"])
            ):
                raise HTTPException(422, "不能用于正式生产")
            c.execute(
                """UPDATE batches SET cfg=%s,no_refill=%s,status='running',reason='',started=now(),
             empty_rounds=0,failures=0,served=coalesce((SELECT min(served) FROM batches WHERE status='running'),served) WHERE id=%s""",
                (db.J(cfg), only, bid),
            )
            c.execute("INSERT INTO events(batch,note) VALUES(%s,'继续执行')", (bid,))
        else:
            raise HTTPException(409, "批次状态已变化，请刷新")
    return {"ok": True}


@router.get("/batches")
def batches():
    return db.query("""SELECT b.*,b.elapsed+CASE WHEN b.status='running' THEN extract(epoch from now()-b.started) ELSE 0 END seconds,coalesce(s.counts,'{}') counts,coalesce(a.n,0) calls,coalesce(a.spent,0) spent,coalesce(a.unpriced,0) unpriced
        FROM batches b LEFT JOIN (SELECT batch,jsonb_object_agg(stage,n) counts FROM
          (SELECT batch,stage,count(*) n FROM items GROUP BY batch,stage) x GROUP BY batch) s ON b.id=s.batch
        LEFT JOIN (SELECT batch,count(*) n,sum(cost) spent,count(*) FILTER(WHERE cost IS NULL AND status='ok') unpriced
          FROM calls GROUP BY batch) a ON a.batch=b.id ORDER BY b.created DESC""")


@router.get("/events")
async def events(request: Request):
    async def stream():
        last = 0
        tick = 0
        while not await request.is_disconnected():
            r = await asyncio.to_thread(
                db.one, "SELECT coalesce(max(id),0) seq FROM events"
            )
            if last != r["seq"] or tick % 10 == 0:
                last = r["seq"]
                yield (
                    "data: "
                    + json.dumps(
                        {
                            "seq": last,
                            "worker": time.time()
                            - (await asyncio.to_thread(db.get, "heartbeat", 0))
                            < 26,
                        }
                    )
                    + "\n\n"
                )
            tick += 1
            await asyncio.sleep(1.5)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/items")
def items(batch: str = ""):
    return db.query(
        """SELECT i.id,batch,seq,stage,i.created,updated,i.reason,i.docs,b.title,b.cfg->>'source' source,
    payload->'gold'->>'question' question,payload->'correct' correct,payload->'audit'->'score' score
    FROM items i JOIN batches b ON b.id=i.batch WHERE (batch=%s OR (%s='' AND stage='done')) AND stage!='empty'
    ORDER BY updated DESC""",
        batch,
        batch,
    )


@router.get("/log/{bid}")
def logs(bid: str):
    return db.query(
        "SELECT note,created FROM events WHERE batch=%s ORDER BY id DESC LIMIT 60", bid
    )


@router.get("/items/{iid}")
def detail(iid: str):
    i = db.one("SELECT * FROM items WHERE id=%s", iid)
    if not i:
        raise HTTPException(404)
    docs = db.resources(i["docs"])
    i["context"] = materials.context(docs)
    i["sources"] = [
        {
            "name": r["name"],
            "url": r["url"],
            "id": r["id"],
            "license": r["meta"].get("license", ""),
        }
        for r in docs
    ]
    return i


@router.post("/items/{iid}/revoke")
def revoke(iid: str):
    r = db.one(
        "UPDATE items SET stage='revoked',updated=now(),reason='人工打回' WHERE id=%s AND stage='done' RETURNING batch",
        iid,
    )
    if not r:
        raise HTTPException(409, "样本已更新")
    db.event(r["batch"], "人工打回 · " + iid)
    return {"ok": True}


@router.get("/calls")
def calls(batch: str = ""):
    return db.query(
        """SELECT id,created,ended,role,model,provider,status,input,output,cost,batch,item,error,attempt,backup FROM calls
        WHERE (%s='' OR batch=%s) ORDER BY id DESC LIMIT 500""",
        batch,
        batch,
    )


@router.post("/export/{fmt}")
def selected(fmt: str, ids: list[str]):
    if not ids:
        raise HTTPException(422, "请选择样本")
    return exports.export(fmt, "", ids)


@router.get("/export/{fmt}")
def download(fmt: str, batch: str = "", ids: str = ""):
    return exports.export(fmt, batch, ids.split(",") if ids else [])
