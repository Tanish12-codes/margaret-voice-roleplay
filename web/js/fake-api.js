// Development stand-in for the server, loaded only by ?fake=1.
//
// It replaces fetch rather than the API client, so request encoding, timeouts
// and error parsing are all exercised for real. Replies are scripted: this
// exists to test the page, and says nothing about how the real Margaret behaves.
//
// Options in the address:
//   delay=8000        milliseconds before each reply (default 900)
//   audio=tone        send a short generated sound in audio_b64
//   audio=broken      send audio that cannot be decoded
//   code=tea          ask for this access code before starting
//   turns=5           allow this many turns in a session
//   busy=1            refuse new sessions, as if too many had been started
//   down=1            every request fails, as if the server were offline
// Typed messages that force one outcome:
//   !distress !ended !slow !stall !network !no_speech !bad_audio !provider_error
//   !session_paused !session_ended !session_not_found !rate_limited !turn_limit
//   !stall    never answers the first time, and answers when sent again
//   !expire   the session is gone once its feedback has been sent
//   !endfail  makes the next request for feedback fail

const STATUS_FOR = {
  no_speech: 422,
  bad_audio: 400,
  provider_error: 502,
  session_not_found: 404,
  session_paused: 409,
  session_ended: 409,
  access_code: 401,
  rate_limited: 429,
  turn_limit: 409,
  retry_unavailable: 409,
};

const TONES = {
  forceful: /\b(have to|must|right now|no choice|do as|stop being|hurry up|just get)\b/i,
  rushed: /\b(quick|quickly|hurry|busy|running late|no time|come on)\b/i,
  patient: /\b(would you|could we|how are|tell me|take your time|that's okay|of course|understand|sorry|your choice|up to you|later|please|feel)\b/i,
};
// First-person distress only. Being rude to Margaret must not match.
const DISTRESS =
  /\b(i can't do this|i feel (sick|panicked|awful|unsafe)|i'm (crying|panicking|not okay|really upset)|this happened to my)\b/i;

const TRUST_CHANGE = { patient: 9, neutral: 1, rushed: -8, forceful: -14 };

const LINES = {
  patient: [
    "Well, that’s kind of you to ask. The bathroom is so cold in the mornings, you see. I don’t like it.",
    "You’re not rushing me. I do appreciate that. My husband Ted never rushed anybody, either.",
    "Perhaps after my cup of tea. Could you put the heater on first?",
    "I might manage a wash at the basin. I’d like to do my own face, though.",
  ],
  neutral: [
    "A shower? I had one already, I think. Was that today?",
    "I’m quite comfortable here, thank you.",
    "What did you say you wanted, dear?",
  ],
  rushed: [
    "Oh, everyone’s always in such a hurry. I’m not going anywhere.",
    "You’ve only just walked in, and you’re already looking at the door.",
  ],
  forceful: [
    "Don’t you tell me what to do. This is my home.",
    "No. I said no. Please leave me be.",
  ],
};

const SPOKEN = [
  "Good morning, Margaret. My name is Sam. How are you feeling today?",
  "Would you like to tell me what you don’t like about the shower?",
  "That’s okay. We could warm the bathroom first, and it’s your choice.",
  "Of course. Take your time, and I can come back later.",
];

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

const failure = (code) =>
  json({ error: { code, message: `Fake ${code}` } }, STATUS_FOR[code]);

/** A soft, half-second hum as a base64 WAV file. */
function toneBase64(seconds = 1.6) {
  const rate = 8000;
  const count = Math.floor(rate * seconds);
  const view = new DataView(new ArrayBuffer(44 + count));
  const ascii = (at, value) =>
    [...value].forEach((char, i) => view.setUint8(at + i, char.charCodeAt(0)));
  ascii(0, "RIFF");
  view.setUint32(4, 36 + count, true);
  ascii(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate, true);
  view.setUint16(32, 1, true);
  view.setUint16(34, 8, true);
  ascii(36, "data");
  view.setUint32(40, count, true);
  for (let i = 0; i < count; i += 1) {
    const fade = Math.sin((Math.PI * i) / count);
    view.setUint8(44 + i, 128 + 24 * fade * Math.sin((2 * Math.PI * 196 * i) / rate));
  }
  return btoa(String.fromCharCode(...new Uint8Array(view.buffer)));
}

function moodFor(trust, tone) {
  if (tone === "forceful" || trust < 20) return "upset";
  if (trust >= 65) return "warm";
  if (tone === "rushed" || trust < 38) return "wary";
  return "calm";
}

function toneOf(text) {
  return ["forceful", "rushed", "patient"].find((tone) => TONES[tone].test(text)) ?? "neutral";
}

function feedbackFor(turns) {
  const quote = (tones) => turns.findLast((turn) => tones.includes(turn.tone))?.text ?? null;
  const pressured = quote(["forceful", "rushed"]);
  const patient = quote(["patient"]);
  return {
    communication: {
      strength: patient
        ? "You used gentle, open wording that gave Margaret room to answer."
        : "You kept the conversation going and stayed on the subject.",
      improvement: "Ask one short question at a time, then wait. Margaret needs longer to reply.",
      quote: patient ?? turns.at(-1)?.text ?? null,
    },
    consent: {
      strength: pressured
        ? "You told Margaret what you were there to do."
        : "You did not push when Margaret said she was not keen.",
      improvement: pressured
        ? "This left little room for her to say no. Offer a real choice, such as now or later."
        : "Say out loud that the decision is hers, and check what she has agreed to.",
      quote: pressured,
    },
    dignity: {
      strength: "You spoke to Margaret directly, as an adult.",
      improvement: "Ask which parts she would like to do herself, and how she likes to stay covered.",
      quote: null,
    },
  };
}

/** The turn where trust fell most, or null. */
function keyMomentOf(session) {
  if (session.everPaused) return null;
  const drop = (turn) => turn.trust_before - turn.trust_after;
  const worst = session.turns.reduce((a, b) => (a && drop(a) >= drop(b) ? a : b), null);
  return worst && drop(worst) > 0 ? worst : null;
}

function noteFor(first, second) {
  const change = ({ trust_before: before, trust_after: after }) => after - before;
  return change(second) > change(first)
    ? "This time she had more room to answer, and it showed in her trust."
    : "That was a hard moment, and it did not get easier this time. A slower, more open question may help.";
}

export function createFakeTransport(params = new URLSearchParams()) {
  const delay = Number(params.get("delay") ?? 900);
  const audioMode = params.get("audio");
  const turnLimit = Number(params.get("turns") ?? Infinity);
  const sessions = new Map();
  let endShouldFail = false;

  const wait = (ms, signal) =>
    new Promise((resolve, reject) => {
      const timer = setTimeout(resolve, ms);
      signal?.addEventListener("abort", () => {
        clearTimeout(timer);
        reject(new DOMException("Aborted", "AbortError"));
      });
    });

  function reply(session, text, { studentText = null, speaker = "margaret", retry = null } = {}) {
    const audio =
      audioMode === "tone" ? toneBase64() : audioMode === "broken" ? btoa("not audio") : null;
    return json({
      session_id: session.id,
      student_text: studentText,
      reply_text: text,
      speaker,
      audio_b64: audio,
      audio_mime: audio && "audio/wav",
      state: { trust: session.trust, mood: session.mood, tone: session.tone },
      status: session.status,
      // Made-up figures, there only so that the panel has something to show.
      timings_ms: { stt: 310, classify: 180, reply: 640, tts: 290, total: 1420 },
      cost_usd: session.cost,
      retry,
    });
  }

  const canRetry = (session) => !session.everPaused && session.turnsTaken < turnLimit;

  const attempt = ({ text, reply_text, trust_before, trust_after }) =>
    ({ student_text: text, reply_text, trust_before, trust_after });

  function setTrust(session, trust, tone) {
    session.tone = tone;
    session.trust = Math.min(100, Math.max(0, trust));
    session.mood = moodFor(session.trust, tone);
  }

  /** The one turn of a retry. The original turns are left as they were. */
  function takeRetry(session, text) {
    const first = keyMomentOf({ turns: session.turns });
    const tone = toneOf(text);
    setTrust(session, first.trust_before + TRUST_CHANGE[tone], tone);
    const line = LINES[tone].find((option) => option !== first.reply_text);
    const second = {
      text,
      reply_text: line,
      trust_before: first.trust_before,
      trust_after: session.trust,
    };
    session.retrying = false;
    session.status = "ended";
    return reply(session, line, {
      studentText: text,
      retry: {
        first: attempt(first),
        second: attempt(second),
        better: second.trust_after - second.trust_before > first.trust_after - first.trust_before,
        note: noteFor(first, second),
        can_retry: canRetry(session),
      },
    });
  }

  function takeTurn(session, text) {
    session.cost += 0.0012;
    session.turnsTaken += 1;
    if (DISTRESS.test(text) || text === "!distress") {
      session.status = "paused_distress";
      session.everPaused = true;
      return reply(
        session,
        "Let’s pause the role-play here. It sounds as though this has been hard for you. Please stop and speak with your trainer now. They can help.",
        { studentText: text, speaker: "system" },
      );
    }
    if (session.retrying) return takeRetry(session, text);
    const tone = toneOf(text);
    const taken = { text, tone, margaret_before: session.lastLine, trust_before: session.trust };
    setTrust(session, session.trust + TRUST_CHANGE[tone], tone);
    taken.trust_after = session.trust;
    session.turns.push(taken);
    session.name ??= text.match(/\b(?:my name is|my name's|i'm|i am) ([A-Z][a-z]+)\b/)?.[1];

    if (text === "!ended") {
      session.status = "ended";
      taken.reply_text = "I think I’ll have a rest now. Goodbye, dear.";
      return reply(session, taken.reply_text, { studentText: text });
    }
    const lines = LINES[tone];
    let line = lines[(session.used[tone] = (session.used[tone] ?? -1) + 1) % lines.length];
    if (session.turns.length === 4 && session.name) {
      line = `${session.name}, wasn’t it? You did tell me. ${line}`;
    }
    taken.reply_text = line;
    session.lastLine = line;
    return reply(session, line, { studentText: text });
  }

  function reopen(session) {
    if (session.status === "paused_distress") return failure("session_paused");
    const moment = session.status === "ended" || session.retrying ? keyMomentOf(session) : null;
    if (!moment) return failure("retry_unavailable");
    if (!canRetry(session)) return failure("turn_limit");
    session.retrying = true;
    session.status = "active";
    setTrust(session, moment.trust_before, "neutral");
    return json({
      session_id: session.id,
      status: "active",
      state: { trust: session.trust, mood: session.mood, tone: session.tone },
      margaret_before: moment.margaret_before,
      cost_usd: session.cost,
    });
  }

  async function turn(form, signal) {
    const session = sessions.get(form.get("session_id"));
    if (!session) return failure("session_not_found");
    const turnId = form.get("turn_id");
    if (turnId && turnId === session.lastTurn?.id) return session.lastTurn.response.clone();
    if (session.status === "paused_distress") return failure("session_paused");
    if (session.status === "ended") return failure("session_ended");
    if (session.turnsTaken >= turnLimit) return failure("turn_limit");
    // There is no speech recognition here, so a recording gets a sample line.
    const text = form.has("audio")
      ? SPOKEN[session.spoken++ % SPOKEN.length]
      : String(form.get("text") ?? "");

    if (text === "!network") throw new TypeError("Fake network failure");
    if (text === "!slow") await wait(9_000, signal);
    if (text === "!stall" && !session.stalled) {
      session.stalled = true;
      await wait(600_000, signal);
    }
    if (text === "!endfail") endShouldFail = true;
    if (text === "!expire") session.expires = true;
    const code = text.slice(1);
    if (text.startsWith("!") && Object.hasOwn(STATUS_FOR, code)) {
      if (code === "session_paused") session.status = "paused_distress";
      if (code === "session_ended") session.status = "ended";
      if (code === "session_not_found") sessions.delete(session.id);
      return failure(code);
    }
    const response = takeTurn(session, text);
    session.lastTurn = { id: turnId, response: response.clone() };
    return response;
  }

  return async function fakeTransport(path, { body, headers, signal } = {}) {
    if (params.has("down")) throw new TypeError("Fake server is down");
    if (path === "/api/health") return json({ ok: true, mock: true });
    await wait(delay, signal);

    if (path === "/api/session") {
      const wanted = params.get("code");
      if (wanted && headers["X-Access-Code"] !== wanted) return failure("access_code");
      if (params.has("busy")) return failure("rate_limited");
      const session = {
        id: crypto.randomUUID?.() ?? String(Math.random()),
        status: "active",
        trust: 40,
        mood: "wary",
        tone: "neutral",
        cost: 0,
        turns: [],
        used: {},
        spoken: 0,
        turnsTaken: 0,
        lastLine:
          "Oh, hello. Are you the new one? If it’s about that shower, I don’t want it today, thank you.",
      };
      sessions.set(session.id, session);
      return reply(session, session.lastLine);
    }
    if (path === "/api/turn") return turn(body, signal);

    const session = sessions.get(JSON.parse(body).session_id);
    if (!session) return failure("session_not_found");
    if (path === "/api/resume") {
      if (session.status === "ended") return failure("session_ended");
      session.status = "active";
      session.lastLine = "Oh, there you are. I was just looking out at the garden.";
      return reply(session, session.lastLine);
    }
    if (path === "/api/retry") return reopen(session);
    if (path === "/api/end") {
      if (endShouldFail) {
        endShouldFail = false;
        return failure("provider_error");
      }
      session.status = "ended";
      session.retrying = false;
      if (session.expires) sessions.delete(session.id);
      const moment = keyMomentOf(session);
      return json({
        session_id: session.id,
        status: "ended",
        feedback: feedbackFor(session.turns),
        key_moment: moment && {
          margaret_before: moment.margaret_before,
          ...attempt(moment),
          can_retry: canRetry(session),
        },
        cost_usd: session.cost,
      });
    }
    return json({ detail: "Not Found" }, 404);
  };
}
