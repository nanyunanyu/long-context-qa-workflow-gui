// One isolated Pi transcript per socket. The worker owns tools, transport and secrets.
import { Agent } from "@earendil-works/pi-agent-core";
import {
  createAssistantMessageEventStream,
  contentText,
} from "@earendil-works/pi-ai";
import { WebSocketServer } from "ws";
const server = new WebSocketServer({
  port: 8091,
  host: process.env.LCQA_AGENT_HOST || "0.0.0.0",
  maxPayload: 12 * 1024 * 1024,
});
server.on("connection", (ws) => {
  let pending,
    agent,
    turns = 0;
  function ask(frame) {
    return new Promise((resolve, reject) => {
      if (ws.readyState !== 1 || pending)
        return reject(Error("transport unavailable"));
      pending = { resolve, reject };
      ws.send(JSON.stringify(frame));
    });
  }
  ws.on("error", () => ws.terminate());
  ws.on("close", () => {
    pending?.reject(Error("session ended"));
    agent?.abort();
  });
  ws.on("message", async (raw) => {
    try {
      const data = JSON.parse(raw);
      if (pending) {
        const p = pending;
        pending = null;
        p.resolve(data);
        return;
      }
      if (agent) throw Error("busy");
      const { system, prompt, tools, window } = data;
      const model = {
        id: "lcqa",
        name: "lcqa",
        api: "openai-completions",
        provider: "gateway",
        reasoning: false,
        input: ["text"],
        contextWindow: window,
        maxTokens: 4096,
        cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
      };
      const definitions = tools.map((t) => ({
        ...t,
        label: t.name,
        execute: async (_, args) => {
          const payload = await ask({ op: "tool", name: t.name, args });
          return {
            content: [{ type: "text", text: JSON.stringify(payload) }],
            details: {},
          };
        },
      }));
      const history = [
        { role: "system", content: system },
        { role: "user", content: prompt },
      ];
      function streamFn(_, ctx) {
        const stream = createAssistantMessageEventStream();
        const msg = {
          role: "assistant",
          content: [],
          api: model.api,
          model: model.id,
          provider: model.provider,
          timestamp: Date.now(),
          stopReason: "stop",
          usage: { ...model.cost, totalTokens: 0, cost: model.cost },
        };
        (async () => {
          try {
            if (++turns > 6) throw Error("Agent 超过 6 轮");
            for (const m of ctx.messages.filter(
              (m) => m.role === "toolResult",
            )) {
              if (!history.some((x) => x.tool_call_id === m.toolCallId))
                history.push({
                  role: "tool",
                  tool_call_id: m.toolCallId,
                  content: contentText(m.content),
                });
            }
            const answer = await ask({
              op: "model",
              messages: history,
              turn: turns,
            });
            history.push(answer);
            if (answer.content)
              msg.content.push({ type: "text", text: answer.content });
            for (const t of answer.tool_calls || []) {
              msg.stopReason = "toolUse";
              msg.content.push({
                type: "toolCall",
                id: t.id,
                name: t.function.name,
                arguments: JSON.parse(t.function.arguments),
              });
            }
            stream.push({ type: "done", reason: msg.stopReason, message: msg });
          } catch (e) {
            msg.stopReason = "error";
            msg.errorMessage = e.message;
            stream.push({ type: "error", reason: "error", error: msg });
          }
        })();
        return stream;
      }
      agent = new Agent({
        initialState: { model, tools: definitions, systemPrompt: system },
        streamFn,
        toolExecution: "sequential",
      });
      await agent.prompt(prompt);
      const last = agent.state.messages.at(-1);
      if (last?.role !== "assistant" || last.stopReason !== "stop")
        throw Error(last?.errorMessage || "Agent incomplete");
      ws.send(JSON.stringify({ op: "done", text: contentText(last.content) }));
      ws.close();
    } catch (e) {
      if (ws.readyState === 1) ws.close(1011, "agent failed");
    }
  });
});
