// HTTP client for the role-play API. This is the only file that knows about
// URLs, request encoding or error bodies. The transport is injected, so the
// fake API runs through exactly the same code as the real one.

// Longer than the server's own worst case, where every provider call is retried.
const TURN_TIMEOUT_MS = 75_000;
const DEFAULT_TIMEOUT_MS = 40_000;

const CONTRACT_CODES = new Set([
  "no_speech",
  "session_not_found",
  "session_paused",
  "session_ended",
  "bad_audio",
  "provider_error",
  "access_code",
  "rate_limited",
  "turn_limit",
  "retry_unavailable",
]);

const MOODS = ["calm", "wary", "upset", "warm"];
const TONES = ["patient", "neutral", "rushed", "forceful"];
const STATUSES = ["active", "paused_distress", "ended"];
const TIMINGS = ["stt", "classify", "reply", "tts", "total"];

/**
 * code is one of the contract codes, or one raised on this side:
 * "network", "timeout", "aborted" or "unexpected".
 */
export class ApiError extends Error {
  constructor(code, message, status = 0) {
    super(message || code);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
  }
}

const oneOf = (allowed, value, fallback) =>
  allowed.includes(value) ? value : fallback;

const number = (value) => (Number.isFinite(value) ? value : 0);

const textOrNull = (value) =>
  typeof value === "string" && value.trim() ? value : null;

const trustOf = (value) => Math.min(100, Math.max(0, number(value)));

/** One exchange and what it did to her trust, or null if any of it is missing. */
function parseAttempt(value) {
  const studentText = textOrNull(value?.student_text);
  const replyText = textOrNull(value?.reply_text);
  const scored = Number.isFinite(value?.trust_before) && Number.isFinite(value?.trust_after);
  if (!studentText || !replyText || !scored) return null;
  return {
    studentText,
    replyText,
    trustBefore: trustOf(value.trust_before),
    trustAfter: trustOf(value.trust_after),
  };
}

// Extras to the feedback: if one arrives damaged, the page does without it.
function parseKeyMoment(value) {
  const attempt = parseAttempt(value);
  return (
    attempt && {
      ...attempt,
      margaretBefore: textOrNull(value.margaret_before),
      canRetry: value.can_retry === true,
    }
  );
}

function parseComparison(value) {
  const first = parseAttempt(value?.first);
  const second = parseAttempt(value?.second);
  if (!first || !second) return null;
  return { first, second, note: textOrNull(value.note), canRetry: value.can_retry === true };
}

const parseState = (state) => ({
  trust: trustOf(state?.trust),
  mood: oneOf(MOODS, state?.mood, "calm"),
  tone: oneOf(TONES, state?.tone, "neutral"),
});

export function parseReply(body) {
  if (typeof body?.session_id !== "string" || typeof body.reply_text !== "string") {
    throw new ApiError("unexpected", "The reply was missing required fields");
  }
  const status = oneOf(STATUSES, body.status, "active");
  return {
    sessionId: body.session_id,
    studentText: textOrNull(body.student_text),
    text: body.reply_text,
    // A pause always comes from the system, whatever the speaker field says.
    speaker:
      status === "paused_distress" ? "system" : oneOf(["margaret", "system"], body.speaker, "system"),
    audioB64: textOrNull(body.audio_b64),
    audioMime: textOrNull(body.audio_mime),
    state: parseState(body.state),
    status,
    comparison: status === "paused_distress" ? null : parseComparison(body.retry),
    timings: Object.fromEntries(TIMINGS.map((k) => [k, number(body.timings_ms?.[k])])),
    cost: number(body.cost_usd),
  };
}

export function parseFeedback(body) {
  const area = (value) => {
    if (!value) throw new ApiError("unexpected", "The feedback was incomplete");
    return {
      strength: String(value.strength ?? ""),
      improvement: String(value.improvement ?? ""),
      quote: textOrNull(value.quote),
    };
  };
  return {
    feedback: {
      communication: area(body?.feedback?.communication),
      consent: area(body?.feedback?.consent),
      dignity: area(body?.feedback?.dignity),
    },
    keyMoment: parseKeyMoment(body.key_moment),
    cost: number(body.cost_usd),
  };
}

function extensionFor(mime) {
  if (mime.includes("mp4")) return "m4a";
  if (mime.includes("ogg")) return "ogg";
  if (mime.includes("wav")) return "wav";
  return "webm";
}

export function createApi({ transport = (...args) => fetch(...args) } = {}) {
  async function request(path, { signal, timeout = DEFAULT_TIMEOUT_MS, ...init } = {}) {
    const controller = new AbortController();
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeout);
    const cancel = () => controller.abort();
    if (signal?.aborted) cancel();
    signal?.addEventListener("abort", cancel);

    try {
      const response = await transport(path, { ...init, signal: controller.signal });
      // The body is read inside the timeout too: headers can arrive promptly
      // and the audio still stall.
      const raw = await response.text();
      let body = null;
      try {
        body = JSON.parse(raw);
      } catch {
        // Handled below: a proxy error page, for example, is not JSON.
      }
      if (!response.ok) {
        const code = body?.error?.code;
        throw new ApiError(
          CONTRACT_CODES.has(code) ? code : "unexpected",
          body?.error?.message,
          response.status,
        );
      }
      if (body === null) {
        throw new ApiError("unexpected", "The response was not JSON", response.status);
      }
      return body;
    } catch (error) {
      if (error instanceof ApiError) throw error;
      if (timedOut) throw new ApiError("timeout");
      if (signal?.aborted) throw new ApiError("aborted");
      throw new ApiError("network", error?.message);
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", cancel);
    }
  }

  const postJson = (path, payload, signal) =>
    request(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
    });

  return {
    health: () => request("/api/health", { timeout: 8_000 }),

    async createSession({ accessCode = "", signal } = {}) {
      // Headers carry plain characters only, so anything else cannot be right.
      if (/[^\x20-\x7e]/.test(accessCode)) throw new ApiError("access_code");
      const headers = accessCode ? { "X-Access-Code": accessCode } : {};
      return parseReply(await request("/api/session", { method: "POST", headers, signal }));
    },

    /**
     * Pass either { text } or { audio: Blob }, with a turnId that is unique in
     * the session. The server counts a turn once however often its ID arrives.
     */
    async turn(sessionId, { text, audio, turnId }, signal) {
      const form = new FormData();
      form.append("session_id", sessionId);
      if (turnId) form.append("turn_id", turnId);
      if (audio) form.append("audio", audio, `turn.${extensionFor(audio.type)}`);
      else form.append("text", text);
      return parseReply(
        await request("/api/turn", {
          method: "POST",
          body: form,
          signal,
          timeout: TURN_TIMEOUT_MS,
        }),
      );
    },

    resume: async (sessionId, signal) =>
      parseReply(await postJson("/api/resume", { session_id: sessionId }, signal)),

    /** Goes back to just before the key moment. Safe to repeat. */
    async retry(sessionId, signal) {
      const body = await postJson("/api/retry", { session_id: sessionId }, signal);
      return {
        margaretBefore: textOrNull(body.margaret_before) ?? "",
        state: parseState(body.state),
        cost: number(body.cost_usd),
      };
    },

    end: async (sessionId, signal) =>
      parseFeedback(await postJson("/api/end", { session_id: sessionId }, signal)),
  };
}
