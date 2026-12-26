"""Opt-in deterministic demonstration; never used to replace live errors."""

import time

from . import materials, quality


def step(stage, cfg, item, d, docs, body):
    seq = item["seq"]
    time.sleep(0.35)
    first = f"档案 {seq} 的上次检查记录为累计 {42000 + seq} 次循环。"
    last = f"档案 {seq} 的检查间隔从本次起调整为 6,000 次。"
    if stage == "collect":
        text = (
            first
            + "\n\n"
            + "\n\n".join(
                f"第 {x} 号观察记录：结构无裂纹，试验环境稳定，按规程记录温度和相对湿度，未调整设备。"
                for x in range(1, 501)
            )
            + "\n\n"
            + last
        )
        docs.append(
            materials.save(
                text.encode(), f"离线试验记录 {seq}", "md", meta={"demo": True}
            )
        )
        return "audit"
    if stage == "audit":
        d["audit"] = {
            "pass": True,
            "score": 90,
            "reason": "离线回放 · 证据分布在文首和文尾",
            "tokens": materials.tokens(body),
        }
        return "write"
    if stage == "write":
        d["gold"] = quality.validate(
            {
                "question": f"按档案 {seq}，下一次检查在累计多少次循环时进行？",
                "answer": str(48000 + seq) + " 次",
                "options": [],
                "evidence": [first, last],
                "reason": "上次循环数加新间隔",
            },
            body,
            "short",
        )
        return "judge"
    if stage == "judge":
        count = [2, 0, 4, 1, 2, 5, 3][(seq - 1) % 7]
        d["correct"] = count
        d["runs"] = [
            dict(
                answer=d["gold"]["answer"] if n < count else "6,000 次",
                correct=n < count,
                why="覆盖金标" if n < count else "只给出了新增间隔",
            )
            for n in range(8)
        ]
        return quality.band(count)
    if stage == "review":
        d["review"] = {"valid": True, "why": "离线复验，金标与两处证据相符"}
        return "ablate"
    disputed = seq % 7 == 4
    d["ablation"] = {
        k: {
            "correct": v,
            "answer": d["gold"]["answer"] if v else "无法判断",
            "why": "离线对照",
        }
        for k, v in zip(["none", "truncated", "full"], [False, disputed, True])
    }
    if disputed:
        d["verdict"] = {"decision": "hold", "why": "截断组命中，追加测试仍有争议"}
    return "disputed" if disputed else "done"
