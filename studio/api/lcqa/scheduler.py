"""Batch fairness, admission controls and renewable leases."""

from collections import Counter

from . import db
from .config import ACTIVE


def freeze(c, bid, status, reason):
    c.execute(
        """UPDATE batches SET status=%s,reason=%s,
     elapsed=elapsed+CASE WHEN status='running' THEN extract(epoch FROM now()-started) ELSE 0 END
     WHERE id=%s""",
        (status, reason, bid),
    )
    c.execute("INSERT INTO events(batch,note) VALUES(%s,%s)", (bid, reason))


def claim():
    # Serialize only reservation, not inference. A live lease counts against both
    # batch concurrency and the outstanding target, including review/ablation.
    with db.tx() as c:
        if not c.execute("SELECT pg_try_advisory_xact_lock(76326) locked").fetchone()[
            "locked"
        ]:
            return
        batches = c.execute("""SELECT *,elapsed+extract(epoch from now()-started) seconds FROM batches
            WHERE status='running' ORDER BY served,created FOR UPDATE SKIP LOCKED""").fetchall()
        for b in batches:
            cfg, bid = b["cfg"], b["id"]
            if cfg.get("minutes") and b["seconds"] >= cfg["minutes"] * 60:
                freeze(c, bid, "paused", "已达运行时长上限")
                continue
            states = c.execute(
                """SELECT stage,count(*) n,count(*) FILTER (WHERE lease>now()) busy
                FROM items WHERE batch=%s GROUP BY stage""",
                (bid,),
            ).fetchall()
            counts = Counter({r["stage"]: r["n"] for r in states})
            busy = sum(r["busy"] for r in states)
            active = sum(counts[s] for s in ACTIVE + ["audit"])
            if busy >= cfg["concurrency"]:
                continue
            task = c.execute(
                """SELECT id FROM items WHERE batch=%s AND stage=ANY(%s)
                AND (lease IS NULL OR lease<=now())
                ORDER BY (payload->'audit'->>'score')::float DESC NULLS LAST, seq LIMIT 1 FOR UPDATE SKIP LOCKED""",
                (bid, ACTIVE + ["audit"]),
            ).fetchone()
            if not task:
                total = sum(counts.values()) - counts["empty"]
                held = sum(n for s, n in counts.items() if s.startswith("held_"))
                progress = (
                    total if cfg["mode"] == "fixed" else counts["done"] + held + active
                )
                enough = cfg["mode"] != "continuous" and progress >= cfg["target"]
                if enough or b["no_refill"]:
                    if not active:
                        freeze(
                            c,
                            bid,
                            "staged" if held else "completed",
                            "已到达阶段终点" if held else "本批处理完成",
                        )
                    continue
                if cfg.get("max_packs") and total >= cfg["max_packs"]:
                    if not active:
                        freeze(c, bid, "paused", "材料包上限已达")
                    continue
                if (cfg["source"] != "local" and b["empty_rounds"] >= 3) or (
                    cfg["source"] == "local"
                    and b["empty_rounds"]
                    and not c.execute(
                        "SELECT 1 FROM unnest(%s::text[]) x WHERE NOT EXISTS(SELECT 1 FROM inventory WHERE batch=%s AND doc=x) LIMIT 1",
                        (cfg["docs"], bid),
                    ).fetchone()
                ):
                    if not active:
                        freeze(c, bid, "paused", "材料不足，请补充材料或调整来源")
                    continue
                if counts["collect"] and cfg["source"] != "demo":
                    continue
                if b["failures"] >= 3:
                    if not active:
                        freeze(c, bid, "paused", "连续技术故障，请检查连接后续跑")
                    continue
                task = {"id": db.uid()}
                c.execute(
                    "INSERT INTO items(id,batch,seq) VALUES(%s,%s,%s)",
                    (task["id"], bid, b["next_round"] + 1),
                )
                c.execute(
                    "UPDATE batches SET next_round=next_round+1 WHERE id=%s", (bid,)
                )
            c.execute(
                "UPDATE batches SET served=served+1.0/priority WHERE id=%s", (bid,)
            )
            c.execute(
                "UPDATE calls SET status='interrupted',ended=now() WHERE item=%s AND status='running'",
                (task["id"],),
            )
            item = c.execute(
                """UPDATE items SET owner=%s,lease=now()+interval '45 seconds'
                WHERE id=%s RETURNING *""",
                (db.uid(), task["id"]),
            ).fetchone()
            return item, cfg
