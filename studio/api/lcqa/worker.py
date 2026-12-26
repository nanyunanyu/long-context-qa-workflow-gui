import logging
import os
import threading
import time

from . import db, materials, quality, replay
from .config import Delay, Empty, Pause, Reject
from .gateway import Gateway
from .scheduler import claim, freeze

LOG = logging.getLogger("lcqa")
NEXT = {"audit": "collect", "write": "write", "judge": "judge"}


def execute(i, cfg):
    g = Gateway(i["batch"], i["id"], cfg, owner=i["owner"])
    s = i["stage"]
    d = i["payload"]
    body = materials.context(db.resources(i["docs"])) if s != "collect" else ""
    if cfg["source"] == "demo":
        return replay.step(s, cfg, i, d, i["docs"], body)
    if s == "collect":
        i["docs"] = materials.collect(g, cfg, i["seq"])
        return "audit"
    if s == "audit":
        d["audit"] = materials.audit(g, cfg, i["docs"])
        if not d["audit"]["pass"]:
            raise Reject("审核未通过 · " + str(d["audit"].get("reason", ""))[:200])
        return "write"
    if s == "write":
        d["gold"] = quality.generate(g, cfg, body)
        return "judge"
    if s == "judge":
        d["runs"] = [quality.blind(g, str(n), d["gold"], body) for n in range(8)]
        d["correct"] = sum(x["correct"] for x in d["runs"])
        d["evaluation"] = db.one(
            "SELECT exam_config FROM batches WHERE id=%s", g.batch
        )["exam_config"]
        return quality.band(d["correct"])
    if s == "review":
        return quality.review(g, d, body)
    if s == "ablate":
        return quality.ablate(g, d, body)
    raise RuntimeError("阶段未知")


def process(i, cfg):
    old = i["stage"]
    reason = ""
    pause = False
    delay = 0
    try:
        stage = execute(i, cfg)
        if NEXT.get(old) == cfg["stop"] and (
            old != "judge" or stage in ["review", "ablate", "borderline", "rejected"]
        ):
            i["payload"]["next"] = stage
            stage = "held_" + cfg["stop"]
    except Delay:
        stage = old
        delay = 6
        reason = "等待服务恢复"
    except Pause as e:
        stage = old
        pause = True
        reason = str(e)
    except Empty as e:
        stage = "empty"
        reason = str(e)
    except Reject as e:
        stage = "rejected"
        reason = str(e)
    except Exception as e:
        stage = "failed"
        reason = (
            str(e)[:180]
            if isinstance(e, (RuntimeError, ValueError))
            else type(e).__name__
        )
        LOG.warning("Item %s failed at %s (%s)", i["id"], old, type(e).__name__)
    bid = i["batch"]
    with db.tx() as c:
        b = c.execute("SELECT * FROM batches WHERE id=%s FOR UPDATE", (bid,)).fetchone()
        if b["status"] == "cancelled":
            return
        updated = c.execute(
            """UPDATE items SET stage=%s,docs=%s,payload=%s,reason=%s,owner=NULL,
         lease=CASE WHEN %s>0 THEN now()+interval '6 seconds' ELSE NULL END,updated=now()
         WHERE id=%s AND owner=%s""",
            (stage, i["docs"], db.J(i["payload"]), reason, delay, i["id"], i["owner"]),
        ).rowcount
        if not updated:
            return
        if old == "collect" and stage == "audit":
            c.execute(
                "INSERT INTO inventory SELECT %s,unnest(%s::text[]) ON CONFLICT DO NOTHING",
                (bid, i["docs"]),
            )
        if pause and b["status"] == "running":
            freeze(c, bid, "paused", reason)
        if stage == "failed":
            c.execute("UPDATE batches SET failures=failures+1 WHERE id=%s", (bid,))
        elif stage in [
            "done",
            "borderline",
            "disputed",
            "rejected",
        ] or stage.startswith("held_"):
            c.execute("UPDATE batches SET failures=0 WHERE id=%s", (bid,))
        if stage == "empty" or (stage == "rejected" and old == "audit"):
            c.execute(
                "UPDATE batches SET empty_rounds=empty_rounds+1 WHERE id=%s", (bid,)
            )
        if old == "audit" and stage in ["write", "held_collect"]:
            c.execute("UPDATE batches SET empty_rounds=0 WHERE id=%s", (bid,))
        if not delay:
            c.execute(
                "INSERT INTO events(batch,note) VALUES(%s,%s)",
                (bid, f"#{i['seq']:03} · {old} → {stage} {reason}"),
            )


live = set()
lock = threading.Lock()


def loop():
    while True:
        try:
            job = claim()
            if not job:
                time.sleep(0.7)
                continue
            owner = job[0]["owner"]
            with lock:
                live.add(owner)
            try:
                process(*job)
            finally:
                with lock:
                    live.discard(owner)
        except Exception:
            LOG.exception("Worker failure")
            time.sleep(2)


def main():
    db.migrate()
    for _ in range(int(os.getenv("WORKERS", "6"))):
        threading.Thread(target=loop, daemon=True).start()
    while True:
        try:
            with lock:
                owners = list(live)
            db.run(
                "UPDATE items SET lease=now()+interval '45 seconds' WHERE owner=ANY(%s)",
                owners,
            )
            db.run("""UPDATE calls SET status='interrupted',ended=now()
             WHERE status='running' AND created<now()-interval '5 minutes'
             AND NOT EXISTS (SELECT 1 FROM items WHERE items.id=calls.item AND lease>now())""")
            db.put("heartbeat", time.time())
        except Exception:
            LOG.exception("Heartbeat failed")
        time.sleep(8)


if __name__ == "__main__":
    main()
