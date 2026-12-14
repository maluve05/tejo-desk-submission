// The only file that calls fetch. Same-origin, relative URLs only (CSP connect-src 'self').
// Identity comes from the HttpOnly session cookie; no user id or role is ever sent in a body.

import type {
  AuditVerify,
  ComplianceRadar,
  SecurityTelemetry,
  ApproveResponse,
  Briefing,
  ChatMessage,
  ChatReply,
  EarningsNote,
  FundLimits,
  InboxItem,
  InboxResponse,
  Me,
  Transcript,
} from "./types";

/** Base error. `message` is always a short, plain sentence that is safe to show (S23). */
export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}
export class NotLoggedIn extends ApiError {}
export class AccessDenied extends ApiError {}
export class NotFound extends ApiError {}
export class RateLimited extends ApiError {}
export class ServerError extends ApiError {}
/** The person stopped waiting (AbortController). Not an error to show. */
export class Cancelled extends ApiError {}
/** Voice could not run (503 fallback, 429, or any failure). Text chat still works. */
export class VoiceUnavailable extends ApiError {}

let onNotLoggedIn: () => void = () => {};

/** SessionContext registers this: a 401 anywhere clears the session and shows the login page. */
export function setNotLoggedInHandler(fn: () => void): void {
  onNotLoggedIn = fn;
}

type Body = { json: unknown } | { raw: Blob; type: string } | undefined;

async function send(method: "GET" | "POST", path: string, body?: Body, signal?: AbortSignal): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let payload: BodyInit | undefined;
  if (method === "POST") {
    headers["X-Tejo-CSRF"] = "1";
    if (body && "raw" in body) {
      headers["Content-Type"] = body.type;
      payload = body.raw;
    } else {
      headers["Content-Type"] = "application/json";
      payload = JSON.stringify(body ? body.json : {});
    }
  }
  try {
    return await fetch(path, {
      method,
      headers,
      body: payload,
      credentials: "same-origin",
      cache: "no-store",
      redirect: "error",
      signal,
    });
  } catch {
    if (signal?.aborted) throw new Cancelled(0, "Stopped waiting.");
    throw new ServerError(0, "Can't reach Tejo Desk. Check your connection and try again.");
  }
}

function errorFor(res: Response): ApiError {
  switch (res.status) {
    case 401:
      return new NotLoggedIn(401, "Please sign in again.");
    case 403:
      return new AccessDenied(403, "You don't have access to this.");
    case 404:
      return new NotFound(404, "This item could not be found.");
    case 429:
      return new RateLimited(429, "Too many requests. Wait a moment and try again.");
    default:
      if (res.status >= 500) return new ServerError(res.status, "Something went wrong on our side. Try again in a moment.");
      return new ApiError(res.status, "That request could not be completed.");
  }
}

interface Opts {
  quiet401?: boolean;
  signal?: AbortSignal;
}

async function json<T>(method: "GET" | "POST", path: string, body?: Body, opts: Opts = {}): Promise<T> {
  const res = await send(method, path, body, opts.signal);
  if (!res.ok) {
    if (res.status === 401 && !opts.quiet401) onNotLoggedIn();
    throw errorFor(res);
  }
  try {
    return (await res.json()) as T;
  } catch {
    if (opts.signal?.aborted) throw new Cancelled(0, "Stopped waiting.");
    throw new ServerError(res.status, "Something went wrong on our side. Try again in a moment.");
  }
}

const enc = encodeURIComponent;

export const api = {
  me: () => json<Me>("GET", "/api/me", undefined, { quiet401: true }),
  login: (username: string, password: string) =>
    json<Me>("POST", "/api/login", { json: { username, password } }, { quiet401: true }),
  /** The client chat needs no password: the server picks a fictional client. */
  guest: () => json<Me>("POST", "/api/guest", { json: {} }, { quiet401: true }),
  logout: () => json<{ ok: boolean }>("POST", "/api/logout", undefined, { quiet401: true }),

  chat: (message: string, signal?: AbortSignal) =>
    json<ChatReply>("POST", "/api/client/chat", { json: { message } }, { signal }),
  messages: () => json<{ messages: ChatMessage[] }>("GET", "/api/client/messages"),
  /** "Ask my adviser": passes the client's own question to their adviser's inbox. */
  handoff: (text: string) => json<{ id: string; status: string }>("POST", "/api/client/handoff", { json: { text } }),

  inbox: () => json<InboxResponse>("GET", "/api/staff/inbox?status=open"),
  inboxItem: (id: string) => json<InboxItem>("GET", `/api/staff/inbox/${enc(id)}`),
  approve: (id: string, text: string) =>
    json<ApproveResponse>("POST", `/api/staff/inbox/${enc(id)}/approve`, { json: { text } }),

  limits: (signal?: AbortSignal) => json<FundLimits>("GET", "/api/staff/limits", undefined, { signal }),

  earningsNote: (equiblesId: string, signal?: AbortSignal) =>
    json<EarningsNote>("POST", "/api/analyst/earnings-note", { json: { equibles_id: equiblesId } }, { signal }),
  approveNote: (id: string, text: string) =>
    json<{ ok: boolean }>("POST", `/api/analyst/earnings-note/${enc(id)}/approve`, { json: { text } }),

  briefing: (refresh: boolean, signal?: AbortSignal) =>
    json<Briefing>("GET", `/api/analyst/briefing?refresh=${refresh ? 1 : 0}`, undefined, { signal }),

  radar: (signal?: AbortSignal) =>
    json<ComplianceRadar>("GET", "/api/compliance/radar", undefined, { signal }),
  telemetry: (signal?: AbortSignal) =>
    json<SecurityTelemetry>("GET", "/api/security/telemetry", undefined, { signal }),
  auditVerify: () => json<AuditVerify>("GET", "/api/security/audit-verify"),

  /** Speaks one of this client's own bot messages, by id. Never free text. */
  async speak(messageId: string): Promise<{ audio: Blob; truncated: boolean }> {
    const res = await send("POST", "/api/voice/speak", { json: { message_id: messageId } });
    if (res.status === 401) onNotLoggedIn();
    const type = res.headers.get("Content-Type") ?? "";
    if (!res.ok || !type.startsWith("audio/mpeg")) {
      throw new VoiceUnavailable(res.status, "Voice unavailable, text still works.");
    }
    return { audio: await res.blob(), truncated: res.headers.get("X-Tejo-Voice-Truncated") === "1" };
  },

  /** Sends a short recording; the transcript goes into the text box, never sent automatically. */
  async listen(audio: Blob, signal?: AbortSignal): Promise<Transcript> {
    const res = await send("POST", "/api/voice/listen", { raw: audio, type: audio.type || "audio/webm" }, signal);
    if (res.status === 401) onNotLoggedIn();
    if (!res.ok) throw new VoiceUnavailable(res.status, "Voice unavailable, text still works.");
    try {
      const data = (await res.json()) as Partial<Transcript>;
      return { text: String(data.text ?? ""), language: String(data.language ?? "") };
    } catch {
      throw new VoiceUnavailable(res.status, "Voice unavailable, text still works.");
    }
  },
};
