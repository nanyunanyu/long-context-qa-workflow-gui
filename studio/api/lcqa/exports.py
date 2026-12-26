import json
import tempfile
import zipfile

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from . import db
from .materials import context


def export(fmt, batch, ids):
    if fmt not in ("zip", "jsonl"):
        raise HTTPException(404)
    rows = db.query(
        """SELECT i.id,i.batch,i.docs,i.payload,b.cfg,b.title FROM items i JOIN batches b ON b.id=i.batch
       WHERE stage='done' AND (%s='' OR batch=%s) AND (%s OR i.id=ANY(%s)) ORDER BY i.batch,i.seq""",
        batch,
        batch,
        not ids,
        ids,
    )
    if len({r["cfg"]["source"] == "demo" for r in rows}) > 1:
        raise HTTPException(422, "正式样本与离线回放必须分别导出")
    if ids and set(ids) != {r["id"] for r in rows}:
        raise HTTPException(409, "部分样本已失效，请刷新清单后重试")
    if not rows:
        raise HTTPException(404, "没有可交付样本")
    buf = tempfile.SpooledTemporaryFile(max_size=4 * 1024 * 1024, dir=db.DATA)
    archive = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) if fmt == "zip" else None
    manifest = []
    for i in rows:
        mid = i["id"]
        d = i["payload"]
        docs = db.resources(i["docs"])
        text = context(docs)
        gold = d["gold"]
        if (
            len(docs) != len(i["docs"])
            or len(d["runs"]) != 8
            or not d.get("ablation")
            or not gold["evidence"]
            or len(gold["spans"]) != len(gold["evidence"])
            or any(text[a:b] != e for e, (a, b) in zip(gold["evidence"], gold["spans"]))
        ):
            raise HTTPException(409, "证据或作答记录不完整")
        sample = dict(
            version=1,
            id=mid,
            batch=i["batch"],
            topic=i["cfg"]["area"],
            demo=i["cfg"]["source"] == "demo",
            context=text,
            type="choice" if gold["options"] else "short",
            **{
                k: gold[k]
                for k in (
                    "question",
                    "options",
                    "answer",
                    "reason",
                    "evidence",
                    "spans",
                )
            },
            sources=[
                {
                    "id": m["id"],
                    "title": m["name"],
                    "url": m["url"],
                    "license": m["meta"].get("license", ""),
                    "collected": m["created"].isoformat(),
                }
                for m in docs
            ],
            correct_count=d["correct"],
            tokens=d["audit"]["tokens"],
            evaluation=d.get("evaluation"),
        )
        manifest.append(mid)
        if archive:
            archive.writestr(
                mid + "/sample.json", json.dumps(sample, ensure_ascii=False, indent=2)
            )
            archive.writestr(mid + "/context.md", text)
            archive.writestr(
                mid + "/inspection.json", json.dumps(d, ensure_ascii=False, indent=2)
            )
            archive.writestr(
                mid + "/quality.md",
                f"# {i['title']}\n\n{gold['question']}\n\n标准答案：{gold['answer']}\n\n判分：{d['correct']}/8\n\n{gold['reason']}\n\n消融：{d.get('verdict', {}).get('why', '已通过')}",
            )
            for m in docs:
                archive.write(
                    db.DATA / "originals" / m["raw"], mid + "/source/" + m["raw"]
                )
                archive.writestr(mid + "/converted/" + m["id"] + ".md", m["body"])
        else:
            buf.write((json.dumps(sample, ensure_ascii=False) + "\n").encode())
    if archive:
        archive.writestr(
            "manifest.json",
            json.dumps({"version": 1, "count": len(rows), "samples": manifest}),
        )
        archive.close()
    buf.seek(0)

    def chunks():
        with buf:
            while data := buf.read(65536):
                yield data

    return StreamingResponse(
        chunks(),
        media_type="application/zip" if archive else "application/x-ndjson",
        headers={
            "Content-Disposition": f'attachment; filename="lcqa-{len(rows)}.{fmt}"'
        },
    )
