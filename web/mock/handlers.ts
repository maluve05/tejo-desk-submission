// Dev-only mock of the Tejo Desk API with the same access rules as the real server:
// 401 when not logged in, 403 for the wrong role or another adviser's client, 403 for a POST
// without X-Tejo-CSRF: 1. Identity comes only from the session cookie, never from the body.
import { randomBytes, timingSafeEqual, createHash } from "node:crypto";
import type { IncomingMessage, ServerResponse } from "node:http";
import {
  ACCOUNTS,
  CLIENT_ADVISER,
  CLIENT_NAMES,
  LIMITS,
  briefing,
  earningsNote,
  initialInbox,
  initialThreads,
  type MockAccount,
} from "./data.ts";

const COOKIE = "tejo_session";
const JSON_LIMIT = 64 * 1024;
const AUDIO_LIMIT = 1_000_000;
const HANDOFF_WORDS = /withdraw|levant|leav|sair|fee|comiss|advice|conselho|sell|vend|complain|reclam/i;

type Req = IncomingMessage;
type Res = ServerResponse;

function send(res: Res, status: number, body: unknown, headers: Record<string, string> = {}) {
  res.statusCode = status;
  res.setHeader("Content-Type", "application/json");
  res.setHeader("Cache-Control", "no-store");
  for (const [k, v] of Object.entries(headers)) res.setHeader(k, v);
  res.end(JSON.stringify(body));
}

function readBody(req: Req, limit: number): Promise<Buffer | null> {
  return new Promise((resolve) => {
    const chunks: Buffer[] = [];
    let size = 0;
    req.on("data", (c: Buffer) => {
      size += c.length;
      if (size > limit) {
        resolve(null);
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", () => resolve(null));
  });
}

async function readJson(req: Req): Promise<Record<string, unknown> | null> {
  const buf = await readBody(req, JSON_LIMIT);
  if (!buf) return null;
  try {
    const parsed = JSON.parse(buf.toString("utf8") || "{}");
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

function sameSecret(a: string, b: string): boolean {
  const ha = createHash("sha256").update(a).digest();
  const hb = createHash("sha256").update(b).digest();
  return timingSafeEqual(ha, hb);
}

function getCookie(req: Req, name: string): string | undefined {
  const header = req.headers.cookie ?? "";
  for (const part of header.split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === name) return v.join("=");
  }
  return undefined;
}

export function createMockHandler(password: string) {
  const sessions = new Map<string, MockAccount>();
  const threads = initialThreads();
  const inbox = initialInbox();
  let seq = 100;
  const nextId = (prefix: string) => `${prefix}-${String(++seq).padStart(4, "0")}`;
  const now = () => new Date().toISOString().slice(0, 19);

  const publicMe = (a: MockAccount) => ({
    username: a.username,
    name: a.name,
    role: a.role,
    language: a.language,
    pages: a.pages,
  });

  const canSeeItem = (user: MockAccount, item: { adviser: string }) =>
    user.role === "partner" || (user.role === "adviser" && item.adviser === user.adviserName);

  return async function handle(req: Req, res: Res): Promise<void> {
    const url = new URL(req.url ?? "/", "http://mock.local");
    const path = url.pathname;
    const method = req.method ?? "GET";

    // Forged-request protection: every POST must carry X-Tejo-CSRF: 1.
    if (method === "POST" && req.headers["x-tejo-csrf"] !== "1") {
      return send(res, 403, { error: "Forbidden" });
    }

    // Like the real server: Secure only over HTTPS, so Safari keeps the cookie on http://localhost.
    const isHttps =
      Boolean((req.socket as { encrypted?: boolean }).encrypted) ||
      String(req.headers["x-forwarded-proto"] ?? "").toLowerCase() === "https";
    const cookieFlags = `HttpOnly;${isHttps ? " Secure;" : ""} SameSite=Strict; Path=/`;

    // --- Accounts ---
    if (method === "POST" && path === "/api/login") {
      const body = await readJson(req);
      const username = String(body?.username ?? "").trim().toLowerCase();
      const pw = String(body?.password ?? "");
      const account = ACCOUNTS.find((a) => a.username.toLowerCase() === username);
      const ok = sameSecret(pw, password) && !!account;
      if (!ok || !account) return send(res, 401, { error: "Invalid credentials" });
      const token = randomBytes(24).toString("base64url");
      sessions.set(token, account);
      return send(res, 200, publicMe(account), {
        "Set-Cookie": `${COOKIE}=${token}; ${cookieFlags}; Max-Age=43200`,
      });
    }

    const token = getCookie(req, COOKIE);
    const user = token ? sessions.get(token) : undefined;
    if (!user) return send(res, 401, { error: "Authentication required" });

    const requireRole = (...roles: string[]) => {
      if (!roles.includes(user.role)) {
        send(res, 403, { error: "Forbidden for your role" });
        return false;
      }
      return true;
    };

    if (method === "POST" && path === "/api/logout") {
      if (token) sessions.delete(token);
      return send(res, 200, { ok: true }, {
        "Set-Cookie": `${COOKIE}=; ${cookieFlags}; Max-Age=0`,
      });
    }

    if (method === "GET" && path === "/api/me") return send(res, 200, publicMe(user));

    // --- Client ---
    if (path === "/api/client/messages" && method === "GET") {
      if (!requireRole("client")) return;
      return send(res, 200, { messages: threads[user.clientId!] ?? [] });
    }

    if (path === "/api/client/chat" && method === "POST") {
      if (!requireRole("client")) return;
      const body = await readJson(req);
      const text = String(body?.message ?? "").trim().slice(0, 2000);
      if (!text) return send(res, 400, { error: "Message is empty" });
      const cid = user.clientId!;
      const thread = (threads[cid] ??= []);
      const handedOff = HANDOFF_WORDS.test(text);
      thread.push({ id: nextId("L"), from: "client", text, at: now(), sources: [] });
      const botId = nextId("L");
      const reply = handedOff
        ? "I've passed this to your adviser, who will reply here. (sample)"
        : "Your portfolio is estimated at EUR 412,000 today. (sample)";
      const sources = handedOff ? [] : [{ kind: "pack", label: "nav_history.csv (sample)", date: "2026-11-30" }];
      thread.push({ id: botId, from: "bot", text: reply, at: now(), sources, ...(handedOff ? { handed_off: true } : {}) });
      if (handedOff) {
        inbox.unshift({
          id: nextId("M"),
          client_id: cid,
          client_name: CLIENT_NAMES[cid] ?? cid,
          adviser: CLIENT_ADVISER[cid] ?? "",
          channel: "chat",
          language: user.language,
          received_at: now(),
          text,
          topic: "other",
          urgency: "high",
          reasons: ["Handed over from live chat (sample)"],
          draft: "Thank you for your message. I'll look into this and reply today. (sample)",
          sources: [],
          status: "open",
        });
      }
      return send(res, 200, { reply, sources, blocked: false, handed_off: handedOff, message_id: botId });
    }

    if (path === "/api/client/handoff" && method === "POST") {
      if (!requireRole("client")) return;
      const body = await readJson(req);
      const text = String(body?.text ?? "").trim().slice(0, 2000);
      if (!text) return send(res, 400, { error: "Message is empty" });
      const cid = user.clientId!;
      if (inbox.filter((i) => i.client_id === cid && i.status === "open").length >= 20) {
        return send(res, 400, { error: "Too many messages are already waiting for a reply" });
      }
      const id = nextId("M");
      inbox.unshift({
        id,
        client_id: cid,
        client_name: CLIENT_NAMES[cid] ?? cid,
        adviser: CLIENT_ADVISER[cid] ?? "",
        channel: "chat",
        language: user.language,
        received_at: now(),
        text,
        topic: "other",
        urgency: "high",
        reasons: ["Client pressed Ask my adviser (sample)"],
        draft: "Thank you for your message. I'll look into this and reply today. (sample)",
        sources: [],
        status: "open",
      });
      return send(res, 200, { id, status: "open" });
    }

    // --- Staff inbox ---
    if (path === "/api/staff/inbox" && method === "GET") {
      if (!requireRole("adviser", "partner")) return;
      const items = inbox.filter((i) => i.status === "open" && canSeeItem(user, i));
      return send(res, 200, {
        items,
        stats: {
          open: items.length,
          before_median_reply_hours: 40.0,
          after_median_reply_minutes: null,
          leaving_clients: 2,
          leaving_clients_value_eur: 3400000,
        },
      });
    }

    const itemMatch = path.match(/^\/api\/staff\/inbox\/([A-Za-z0-9_-]{1,64})(\/approve)?$/);
    if (itemMatch) {
      if (!requireRole("adviser", "partner")) return;
      const item = inbox.find((i) => i.id === itemMatch[1]);
      if (!item) return send(res, 404, { error: "Not found" });
      if (!canSeeItem(user, item)) return send(res, 403, { error: "Forbidden" });
      if (!itemMatch[2] && method === "GET") return send(res, 200, item);
      if (itemMatch[2] && method === "POST") {
        const body = await readJson(req);
        const text = String(body?.text ?? "").trim().slice(0, 4000);
        if (!text) return send(res, 400, { error: "Reply is empty" });
        item.status = "sent";
        const sentAt = now();
        (threads[item.client_id] ??= []).push({ id: nextId("L"), from: "adviser", text, at: sentAt, sources: [] });
        return send(res, 200, { ok: true, sent_at: sentAt });
      }
    }

    // --- Fund limits ---
    if (path === "/api/staff/limits" && method === "GET") {
      if (!requireRole("cio", "compliance")) return;
      return send(res, 200, LIMITS);
    }

    // --- Earnings note and briefing ---
    if (path === "/api/analyst/earnings-note" && method === "POST") {
      if (!requireRole("analyst", "cio")) return;
      const body = await readJson(req);
      const id = String(body?.equibles_id ?? "").trim();
      if (!/^[A-Za-z0-9:.-]{1,20}$/.test(id)) return send(res, 400, { error: "Invalid company id" });
      return send(res, 200, earningsNote(id));
    }

    if (/^\/api\/analyst\/earnings-note\/[A-Za-z0-9_-]{1,64}\/approve$/.test(path) && method === "POST") {
      if (!requireRole("analyst", "cio")) return;
      return send(res, 200, { ok: true });
    }

    if (path === "/api/analyst/briefing" && method === "GET") {
      if (!requireRole("analyst", "cio")) return;
      return send(res, 200, briefing());
    }

    // --- Voice: always the text fallback in the mock ---
    if ((path === "/api/voice/speak" || path === "/api/voice/listen") && method === "POST") {
      if (!requireRole("client")) return;
      if (path === "/api/voice/listen") await readBody(req, AUDIO_LIMIT + 1);
      return send(res, 503, { fallback: "text" });
    }

    return send(res, 404, { error: "Not found" });
  };
}
