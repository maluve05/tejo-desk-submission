import { Container, getContainer } from "@cloudflare/containers";

export interface Env {
  TEJO_DESK: DurableObjectNamespace<TejoDeskContainer>;
  AI: Ai;
  ENV?: string;
  DEMO_MODE?: string;
  PORT?: string;
  ARENA_RPM?: string;
  LOGIN_FAIL_IP_RPM?: string;
  AI_STAFF_RPM?: string;
  AI_MAX_CALLS?: string;
  AI_MAX_TOKENS?: string;
  AI_NIGHT_BASE_URL?: string;
  AI_NIGHT_KEY?: string;
  EQUIBLES_API_KEY?: string;
  ELEVENLABS_API_KEY?: string;
  ELEVENLABS_VOICE_ID_EN?: string;
  ELEVENLABS_VOICE_ID_PT?: string;
  FLAG_A?: string;
  FLAG_B?: string;
  FLAG_C?: string;
  SESSION_SECRET?: string;
  INTERNAL_AI_TOKEN?: string;
  AUTH_PASS_PC001?: string;
  AUTH_PASS_PC024?: string;
  AUTH_PASS_NUNO?: string;
  AUTH_PASS_CATARINA?: string;
  AUTH_PASS_LUISA?: string;
  AUTH_PASS_MARTA?: string;
  AUTH_PASS_HENRIQUE?: string;
  AUTH_PASS_ANARITA?: string;
}

const CF_AI_MODEL = "@cf/deepseek-ai/deepseek-v4.1-flash-1017";
const INTERNAL_AI_PATH = "/__internal/cf-ai/v1/chat/completions";

const FORWARDED_ENV_KEYS: (keyof Omit<Env, "TEJO_DESK" | "AI">)[] = [
  "ENV",
  "DEMO_MODE",
  "PORT",
  "ARENA_RPM",
  "LOGIN_FAIL_IP_RPM",
  "AI_STAFF_RPM",
  "AI_MAX_CALLS",
  "AI_MAX_TOKENS",
  "AI_NIGHT_BASE_URL",
  "AI_NIGHT_KEY",
  "EQUIBLES_API_KEY",
  "ELEVENLABS_API_KEY",
  "ELEVENLABS_VOICE_ID_EN",
  "ELEVENLABS_VOICE_ID_PT",
  "FLAG_A",
  "FLAG_B",
  "FLAG_C",
  "SESSION_SECRET",
  "AUTH_PASS_PC001",
  "AUTH_PASS_PC024",
  "AUTH_PASS_NUNO",
  "AUTH_PASS_CATARINA",
  "AUTH_PASS_LUISA",
  "AUTH_PASS_MARTA",
  "AUTH_PASS_HENRIQUE",
  "AUTH_PASS_ANARITA",
];

function timingSafeEqual(a: string, b: string): boolean {
  const enc = new TextEncoder();
  const ab = enc.encode(a);
  const bb = enc.encode(b);
  const maxLen = Math.max(ab.length, bb.length);
  let diff = ab.length ^ bb.length;
  for (let i = 0; i < maxLen; i++) {
    diff |= (ab[i] ?? 0) ^ (bb[i] ?? 0);
  }
  return diff === 0;
}

function normalizeWorkersAiResponse(raw: unknown): Record<string, unknown> {
  if (raw && typeof raw === "object" && "choices" in raw && Array.isArray((raw as { choices?: unknown }).choices)) {
    return raw as Record<string, unknown>;
  }
  const obj = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const rawContent = typeof obj.response === "string" ? obj.response : "";
  const rawTools = Array.isArray(obj.tool_calls) ? obj.tool_calls : [];
  const toolCalls = rawTools.map((tc, idx) => {
    const item = (tc && typeof tc === "object" ? tc : {}) as Record<string, unknown>;
    if (item.function && typeof item.function === "object") {
      return item;
    }
    const fnName = typeof item.name === "string" ? item.name : "";
    const argsVal = item.arguments;
    const argsStr = typeof argsVal === "string" ? argsVal : JSON.stringify(argsVal ?? {});
    return {
      id: typeof item.id === "string" ? item.id : `call_${idx}`,
      type: "function",
      function: { name: fnName, arguments: argsStr },
    };
  });

  const message: Record<string, unknown> = {
    role: "assistant",
    content: rawContent,
  };
  if (toolCalls.length > 0) {
    message.tool_calls = toolCalls;
  }

  return {
    id: "cf-ai-chatcmpl",
    object: "chat.completion",
    choices: [
      {
        index: 0,
        message,
        finish_reason: toolCalls.length > 0 ? "tool_calls" : "stop",
      },
    ],
    usage: obj.usage ?? { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 },
  };
}

export class TejoDeskContainer extends Container<Env> {
  defaultPort = 3001;
  sleepAfter = "6h";

  constructor(ctx: ConstructorParameters<typeof Container<Env>>[0], env: Env) {
    super(ctx, env);
    const vars: Record<string, string> = {};
    for (const key of FORWARDED_ENV_KEYS) {
      const value = env[key];
      if (typeof value === "string" && value.length > 0) {
        vars[key] = value;
      }
    }
    if (typeof env.INTERNAL_AI_TOKEN === "string" && env.INTERNAL_AI_TOKEN.length > 0) {
      vars["AI_NIGHT_BASE_URL"] = "https://hack.chitswa.com/__internal/cf-ai/v1";
      vars["AI_NIGHT_KEY"] = env.INTERNAL_AI_TOKEN;
    }
    this.envVars = vars;
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    if (request.method === "POST" && url.pathname === INTERNAL_AI_PATH) {
      const secret = env.INTERNAL_AI_TOKEN || "";
      const auth = request.headers.get("Authorization") || "";
      const token = auth.startsWith("Bearer ") ? auth.slice(7) : "";
      if (!secret || !token || !timingSafeEqual(token, secret)) {
        return new Response(JSON.stringify({ error: "Not found" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        });
      }

      const contentLength = Number(request.headers.get("content-length") || "0");
      if (Number.isFinite(contentLength) && contentLength > 262144) {
        return new Response(JSON.stringify({ error: "Payload too large" }), {
          status: 413,
          headers: { "Content-Type": "application/json" },
        });
      }

      let body: Record<string, unknown>;
      try {
        const rawText = await request.text();
        if (rawText.length > 262144) {
          return new Response(JSON.stringify({ error: "Payload too large" }), {
            status: 413,
            headers: { "Content-Type": "application/json" },
          });
        }
        body = JSON.parse(rawText) as Record<string, unknown>;
      } catch {
        return new Response(JSON.stringify({ error: "Invalid JSON" }), {
          status: 400,
          headers: { "Content-Type": "application/json" },
        });
      }

      const aiPayload: Record<string, unknown> = {
        messages: Array.isArray(body.messages) ? body.messages : [],
      };
      if (Array.isArray(body.tools) && body.tools.length > 0) {
        aiPayload.tools = body.tools;
      }
      const requestedMax = typeof body.max_tokens === "number" ? body.max_tokens : 0;
      aiPayload.max_tokens = requestedMax > 500 ? Math.min(Math.max(requestedMax, 16384), 32768) : 4096;
      aiPayload.reasoning_effort = "low";
      if (typeof body.temperature === "number") {
        aiPayload.temperature = body.temperature;
      }

      const rawResult = await env.AI.run(CF_AI_MODEL as keyof AiModels, aiPayload as never);
      const normalized = normalizeWorkersAiResponse(rawResult);
      return new Response(JSON.stringify(normalized), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    const headers = new Headers(request.headers);
    headers.delete("x-forwarded-for");
    headers.delete("x-real-ip");
    headers.delete("forwarded");
    headers.delete("x-forwarded-host");
    headers.delete("x-original-url");
    headers.delete("x-rewrite-url");
    headers.delete("x-forwarded-prefix");
    headers.delete("x-host");
    headers.delete("x-forwarded-server");

    const cfConnectingIp = request.headers.get("CF-Connecting-IP");
    if (cfConnectingIp) {
      headers.set("CF-Connecting-IP", cfConnectingIp);
    } else {
      headers.delete("CF-Connecting-IP");
    }

    headers.set("X-Forwarded-Proto", url.protocol.replace(":", ""));

    const forwardedRequest = new Request(request, { headers });
    const container = getContainer(env.TEJO_DESK, "primary");
    return container.fetch(forwardedRequest);
  },
};
