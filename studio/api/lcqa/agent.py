"""Pi transport adapter. Every session receives exactly one scoped tool."""

import json
import os

from websockets.sync.client import connect


def run(ask, window, role, key, system, prompt, name, description, tool):
    tools = [
        dict(
            name=name,
            description=description,
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": False,
            },
        )
    ]
    with connect(
        os.environ.get("AGENT_URL", "ws://localhost:8091"),
        max_size=12000000,
        proxy=None,
        close_timeout=2,
    ) as ws:
        ws.send(
            json.dumps(dict(system=system, prompt=prompt, tools=tools, window=window))
        )
        for _ in range(20):
            frame = json.loads(ws.recv(timeout=40))
            if frame["op"] == "done":
                return frame["text"]
            if frame["op"] == "model":
                result = ask(role, key + str(frame["turn"]), frame["messages"], tools)
            elif frame["op"] == "tool" and frame["name"] == name:
                result = tool(frame["args"]["query"][:240])
            else:
                raise ValueError("未知 Agent 操作")
            ws.send(json.dumps(result, ensure_ascii=False))
    raise RuntimeError("Agent 超出轮次")
