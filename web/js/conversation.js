// The conversation controller. It owns the model, coordinates the API, the
// microphone and the voice, and never touches the page: views render the model
// passed to onChange.

import { createMachine } from "./machine.js";
import { MAX_MS, MicError } from "./recorder.js";
import {
  LOST,
  NOTICES,
  TRAINER_FALLBACK,
  micError,
  momentError,
  momentGone,
  turnError,
} from "./copy.js";

// Replies normally take 4 to 9 seconds, so nothing is said about it before then.
const SLOW_AFTER_MS = 10_000;
const RETRY_AFTER_MS = 20_000;
const COUNTDOWN_S = 10;
const MAX_TEXT = 1_000;
const RETRYABLE = new Set(["provider_error", "network", "timeout", "rate_limited", "unexpected"]);

const freshModel = () => ({
  sessionId: null,
  entries: [], // { id, speaker: "student" | "margaret" | "system", text, pending }
  caption: "",
  insight: null, // { state, timings, cost }
  trainerText: "",
  feedback: null, // Kept while a moment is tried again, so nothing can lose it.
  keyMoment: null, // { margaretBefore, studentText, replyText, trustBefore, trustAfter, canRetry }
  retrying: false,
  comparison: null, // { first, second, note, canRetry }
  wasPaused: false,
  lost: null,
  notice: null, // { text, action?: { label, run } }
  draft: null, // text handed back to the input after a failed send
  level: 0,
  secondsLeft: null, // Counts down the end of a long recording.
  slow: false,
  arming: false,
});

/**
 * Leaving loses the session, so check first. Never on the distress screen, or
 * while ending from it: nobody who is upset should be held on the page.
 */
export function shouldConfirmLeaving({ phase, wasPaused }) {
  if (phase === "ending") return !wasPaused;
  return ["ready", "listening", "thinking", "speaking"].includes(phase);
}

export function createConversation({ api, recorder, player, onChange }) {
  const machine = createMachine();
  let mic = { status: "unknown", message: "" }; // unknown | asking | ready | unavailable
  let model = freshModel();
  let run = 0; // Identifies the newest async operation. Older ones are ignored.
  let inFlight = null;
  let countdown = null;
  let held = false; // Is the talk control still being pressed?
  let codeNeeded = false; // Set once the server asks, and kept for the next session.
  let nextId = 1;
  let nextTurn = 1;
  let unanswered = null; // The last turn sent, until a reply to it arrives.

  function patch(changes = {}) {
    model = { ...model, ...changes };
    if (machine.phase !== "listening") {
      clearTimeout(countdown);
      model.secondsLeft = null;
    }
    onChange({ ...model, phase: machine.phase, mic, codeNeeded });
  }

  function newRun() {
    inFlight?.abort();
    inFlight = new AbortController();
    run += 1;
    const mine = run;
    return { signal: inFlight.signal, isStale: () => mine !== run };
  }

  const entry = (speaker, text, pending = false) => ({ id: nextId++, speaker, text, pending });
  const settledEntries = () => model.entries.filter((item) => !item.pending);

  // ---- Replies ----------------------------------------------------------

  async function accept(reply, task) {
    const entries = settledEntries();
    if (reply.studentText) entries.push(entry("student", reply.studentText));
    if (reply.text) entries.push(entry(reply.speaker, reply.text));
    const shared = {
      sessionId: reply.sessionId,
      entries,
      insight: { state: reply.state, timings: reply.timings, cost: reply.cost },
      slow: false,
      notice: null,
    };

    if (reply.status === "paused_distress") {
      pause(reply.text, reply, shared);
      return;
    }

    machine.send("speak");
    const caption = reply.speaker === "margaret" ? reply.text : model.caption;
    if (reply.comparison) {
      patch({ ...shared, caption, comparison: withoutOfferIfPaused(reply.comparison) });
      await player.play(reply);
      if (!task.isStale()) compare();
      return;
    }
    patch({ ...shared, caption });
    await deliver(reply, task);
    if (!task.isStale() && reply.status === "ended") finish();
  }

  // ---- Trying the key moment again ----------------------------------------

  // The server never offers this after a pause. The page does not rely on it.
  const withoutOfferIfPaused = (item) =>
    item && model.wasPaused ? { ...item, canRetry: false } : item;

  const withdrawn = (item) => item && { ...item, canRetry: false };

  function compare() {
    if (machine.send("compare")) patch({ retrying: false });
  }

  async function tryMoment() {
    const offer = model.comparison ?? model.keyMoment;
    if (!offer?.canRetry || !machine.send("reopen")) return;
    player.unlock();
    player.stop();
    const task = newRun();
    patch({ notice: null });
    try {
      const moment = await api.retry(model.sessionId, task.signal);
      if (task.isStale()) return;
      machine.send("open");
      unanswered = null; // The next turn is a new one, even in the same words.
      patch({
        retrying: true,
        comparison: null,
        draft: null,
        caption: moment.margaretBefore,
        entries: moment.margaretBefore ? [entry("margaret", moment.margaretBefore)] : [],
        insight: { ...model.insight, state: moment.state, cost: moment.cost },
      });
    } catch (error) {
      if (task.isStale()) return;
      if (error.code === "session_paused") return pause("", null);
      machine.send(model.comparison ? "keepCompared" : "keep");
      const gone = momentGone(error.code);
      patch({
        notice: { text: momentError(error.code) },
        keyMoment: gone ? withdrawn(model.keyMoment) : model.keyMoment,
        comparison: gone ? withdrawn(model.comparison) : model.comparison,
      });
    }
  }

  /** Out of a retry: to the comparison if the turn is taken, or the feedback. */
  function leaveMoment() {
    if (!model.retrying) return;
    if (!model.comparison) return finish();
    newRun(); // Margaret is still speaking. Her words are in the comparison.
    player.stop();
    compare();
  }

  /** Returns to the feedback the page already has, when the server cannot help. */
  function keepFeedback(code, changes = {}) {
    machine.send("keep");
    player.stop();
    recorder.release();
    const gone = momentGone(code);
    patch({
      ...changes,
      retrying: false,
      comparison: null,
      draft: null,
      keyMoment: model.wasPaused ? null : gone ? withdrawn(model.keyMoment) : model.keyMoment,
      notice: gone && !model.wasPaused ? { text: momentError(code) } : null,
    });
  }

  /** Shows the safety message first. Sound comes second, and only if it can. */
  function pause(text, reply, shared = {}) {
    machine.send("pause");
    player.stop();
    recorder.release();
    patch({
      ...shared,
      slow: false,
      notice: null,
      trainerText: text || TRAINER_FALLBACK,
      wasPaused: true,
    });
    if (reply) player.play(reply);
  }

  async function deliver(reply, task) {
    const result = await player.play(reply);
    if (task.isStale()) return;
    machine.send("spoken");
    let notice = null;
    if (result === "silent") notice = { text: NOTICES.noVoice };
    if (result === "blocked") {
      notice = {
        text: NOTICES.soundBlocked,
        action: { label: "Play Margaret’s reply", run: () => replay(reply) },
      };
    }
    patch({ notice });
  }

  function replay(reply) {
    if (!machine.send("speak")) return;
    const task = newRun();
    patch({ notice: null });
    deliver(reply, task);
  }

  // ---- Starting, sending, resuming, ending -------------------------------

  function startFailure(code, accessCode) {
    if (code === "rate_limited") return NOTICES.startLimited;
    if (code !== "access_code") return NOTICES.startFailed;
    codeNeeded = true;
    return accessCode ? NOTICES.codeWrong : NOTICES.codeNeeded;
  }

  async function begin(typedCode = "") {
    const accessCode = typedCode.trim();
    if (!machine.send("begin")) return;
    player.unlock();
    const task = newRun();
    patch({ notice: null });
    try {
      const reply = await api.createSession({ accessCode, signal: task.signal });
      if (!task.isStale()) await accept(reply, task);
    } catch (error) {
      if (task.isStale()) return;
      machine.send("fail");
      patch({ notice: { text: startFailure(error.code, accessCode) } });
    }
  }

  /** event is "retry" to replace a request that is still waiting. */
  async function submit(payload, event = "send") {
    if (!machine.send(event)) return;
    unanswered = payload;
    const task = newRun();
    const entries = settledEntries();
    if (payload.text) entries.push(entry("student", payload.text, true));
    patch({ entries, notice: null, level: 0, slow: false, draft: null });
    const retry = { label: "Try again", run: () => submit(payload, "retry") };
    const timers = [
      setTimeout(() => patch({ slow: true }), SLOW_AFTER_MS),
      setTimeout(
        () => patch({ notice: { text: NOTICES.slowReply, action: retry } }),
        RETRY_AFTER_MS,
      ),
    ];
    // Also cleared if the session is ended or the request replaced meanwhile.
    const clearTimers = () => timers.forEach(clearTimeout);
    task.signal.addEventListener("abort", clearTimers);
    try {
      const reply = await api.turn(model.sessionId, payload, task.signal);
      clearTimers();
      if (task.isStale()) return;
      unanswered = null;
      await accept(reply, task);
    } catch (error) {
      clearTimers();
      if (!task.isStale()) turnFailed(error, payload);
    }
  }

  function turnFailed(error, payload) {
    const base = { entries: settledEntries(), slow: false };
    switch (error.code) {
      case "session_paused":
        pause("", null, base);
        return;
      case "session_ended":
        patch(base);
        finish(); // The feedback may still be available.
        return;
      case "session_not_found":
        lose(error.code, base);
        return;
      case "turn_limit":
        machine.send("fail");
        patch({
          ...base,
          notice: {
            text: turnError(error.code),
            action: { label: "End and see feedback", run: finish },
          },
        });
        return;
      default: {
        machine.send("fail");
        const retry = RETRYABLE.has(error.code) && {
          label: "Try again",
          run: () => submit(payload),
        };
        patch({
          ...base,
          draft: payload.text ?? null,
          notice: { text: turnError(error.code), action: retry || undefined },
        });
      }
    }
  }

  const newTurnId = () => String(nextTurn++);

  function sendText(text) {
    const trimmed = text.trim().slice(0, MAX_TEXT);
    if (!trimmed || model.arming) return false;
    if (machine.phase !== "ready") return false;
    // A failed turn goes back in the box. Sent again unchanged, it is the same
    // turn, because the server may have counted it before the reply was lost.
    const same = unanswered?.text === trimmed;
    submit(same ? unanswered : { text: trimmed, turnId: newTurnId() });
    return true;
  }

  async function resume() {
    if (!machine.send("resume")) return;
    player.stop();
    const task = newRun();
    patch({ notice: null });
    try {
      const reply = await api.resume(model.sessionId, task.signal);
      if (!task.isStale()) await accept(reply, task);
    } catch (error) {
      if (task.isStale()) return;
      if (error.code === "session_not_found") return lose(error.code);
      if (error.code === "session_ended") return finish();
      machine.send("fail");
      patch({ notice: { text: NOTICES.resumeFailed } });
    }
  }

  async function finish() {
    if (!machine.send("finish")) return;
    held = false;
    player.stop();
    recorder.release();
    const task = newRun();
    patch({ entries: settledEntries(), notice: null, slow: false, arming: false, level: 0 });
    try {
      const result = await api.end(model.sessionId, task.signal);
      if (task.isStale()) return;
      machine.send("done");
      patch({
        feedback: result.feedback,
        keyMoment: model.wasPaused ? null : result.keyMoment,
        retrying: false,
        comparison: null,
        draft: null,
        insight: { ...model.insight, cost: result.cost },
      });
    } catch (error) {
      if (task.isStale()) return;
      if (LOST[error.code]) return lose(error.code);
      if (model.feedback) return keepFeedback(error.code);
      machine.send("fail");
      patch();
    }
  }

  function lose(code, changes = {}) {
    if (model.feedback) return keepFeedback(code, changes);
    machine.send("lose");
    player.stop();
    recorder.release();
    patch({ ...changes, lost: LOST[code] });
  }

  function restart() {
    if (!machine.send("restart")) return;
    newRun();
    model = freshModel();
    unanswered = null;
    patch();
  }

  // ---- Microphone --------------------------------------------------------

  function micFailed(error) {
    const reason = error instanceof MicError ? error.reason : "busy";
    mic = { status: "unavailable", message: micError(reason) };
  }

  async function allowMic() {
    if (mic.status === "asking") return;
    mic = { status: "asking", message: "" };
    patch();
    try {
      await recorder.open();
      mic = { status: "ready", message: "" };
    } catch (error) {
      micFailed(error);
    }
    patch();
  }

  async function pressTalk() {
    if (held || model.arming || !machine.can("record")) return;
    held = true;
    const wasOpen = recorder.isOpen();
    patch({ arming: true, notice: null });
    try {
      await recorder.start({
        onLevel: (level) => machine.phase === "listening" && patch({ level }),
        onLimit: releaseTalk,
        onLost: () => {
          held = false;
          machine.send("cancel");
          patch({ level: 0, notice: { text: NOTICES.micLost } });
        },
      });
      mic = { status: "ready", message: "" };
    } catch (error) {
      held = false;
      if (machine.phase !== "ready") return patch({ arming: false }); // Ended meanwhile.
      micFailed(error);
      patch({ arming: false, notice: { text: mic.message } });
      return;
    }
    // The press may have ended, or the session, while the browser was asking.
    if (!held || !machine.send("record")) {
      held = false;
      recorder.cancel();
      const text = wasOpen ? NOTICES.tooShort : NOTICES.micReady;
      patch({ arming: false, notice: machine.phase === "ready" ? { text } : null });
      return;
    }
    patch({ arming: false });
    countdown = setTimeout(() => countDown(COUNTDOWN_S), MAX_MS - COUNTDOWN_S * 1_000);
  }

  function countDown(secondsLeft) {
    patch({ secondsLeft });
    if (secondsLeft > 1) countdown = setTimeout(() => countDown(secondsLeft - 1), 1_000);
  }

  async function releaseTalk() {
    if (!held) return;
    held = false;
    if (machine.phase !== "listening") return; // Still arming: pressTalk tidies up.
    const task = newRun();
    const take = await recorder.stop();
    if (task.isStale() || machine.phase !== "listening") return;
    if (!take || take.tooShort || take.silent) {
      machine.send("cancel");
      const text = take && !take.tooShort ? turnError("no_speech") : NOTICES.tooShort;
      patch({ level: 0, notice: { text } });
      return;
    }
    submit({ audio: take.blob, turnId: newTurnId() });
  }

  /** The window lost focus. Speech the student may not know about is dropped. */
  function abandonTalk() {
    if (!held) return;
    held = false;
    if (machine.phase !== "listening") return;
    recorder.cancel();
    machine.send("cancel");
    patch({ level: 0, notice: { text: NOTICES.leftWindow } });
  }

  function dispose() {
    newRun();
    player.stop();
    recorder.release();
  }

  return {
    begin,
    sendText,
    resume,
    finish,
    restart,
    tryMoment,
    leaveMoment,
    allowMic,
    pressTalk,
    releaseTalk,
    abandonTalk,
    dispose,
    warnServerDown() {
      if (machine.phase === "start") patch({ notice: { text: NOTICES.serverDown } });
    },
    refresh: () => patch(),
  };
}
