// Wording for anything that can go wrong. Each message says what happened and
// what the student can do about it.

const TURN_ERRORS = {
  no_speech: "No words came through. Hold the button, speak, then let go.",
  bad_audio: "That recording could not be read. Please try again, or type your words below.",
  provider_error: "The speech service had a problem, so Margaret has not answered yet.",
  network: "The connection dropped before Margaret could answer. Check your internet, then try again.",
  timeout: "Margaret’s reply took too long to arrive.",
  rate_limited: "Too many messages have been sent in a short time. Wait a minute, then try again.",
  turn_limit: "This session has used all of its turns. End the conversation to see your feedback.",
  unexpected: "Something went wrong on our side, so Margaret has not answered yet.",
};

const MIC_ERRORS = {
  denied:
    "The microphone is blocked. Allow it in your browser’s site settings, or type your words instead.",
  missing: "No microphone was found. Plug one in and try again, or type your words instead.",
  busy: "The microphone could not be opened. Another app may be using it. You can type instead.",
  insecure: "The microphone only works over HTTPS or on localhost. You can type instead.",
  unsupported: "This browser cannot record sound. You can type your words instead.",
};

// Nobody could check these turns for distress, so say what the check would have.
const SUPPORT = "If you are finding this hard, stop and talk to your trainer.";
const UNCHECKED = new Set([
  "provider_error",
  "network",
  "timeout",
  "rate_limited",
  "turn_limit",
  "unexpected",
]);

export const turnError = (code) => {
  const known = Object.hasOwn(TURN_ERRORS, code) ? code : "unexpected";
  return UNCHECKED.has(known) ? `${TURN_ERRORS[known]} ${SUPPORT}` : TURN_ERRORS[known];
};
export const micError = (reason) => MIC_ERRORS[reason] ?? MIC_ERRORS.busy;

export const NOTICES = {
  tooShort: "That was very short. Keep holding the button while you speak.",
  micReady: "The microphone is ready. Hold the button and speak.",
  leftWindow: "Recording stopped because you left this window. Nothing was sent.",
  micLost: "The microphone was disconnected. Nothing was sent.",
  soundBlocked: "Your browser is holding back the sound.",
  noVoice: "No voice is available in this browser. Please read Margaret’s words instead.",
  slowReply: "This reply is taking a long time. You can keep waiting, or send it again.",
  startFailed: "The session could not start. Check your connection, then try again.",
  codeNeeded: "Enter the access code you were given, then start again.",
  codeWrong: "That access code did not work. Check it, then try again.",
  startLimited: "Too many sessions have been started from this network. Please try again later, or tell your trainer.",
  serverDown: "The practice server is not answering at the moment. You may not be able to start yet.",
  resumeFailed: "The role-play could not resume. Try again, or end the session.",
};

export const TRAINER_FALLBACK =
  "The role-play has been paused. If anything here has upset you, please stop and talk to your trainer. If you or anyone else is in immediate danger, call emergency services on triple zero, 000, now.";

/** After a pause for distress, reading the feedback is optional. It may still hold
    suggestions, if the student carried on, so this must not say otherwise. */
export const feedbackLead = (wasPaused) =>
  wasPaused
    ? "There is no need to read this now, or at all."
    : "Three things to take into your next conversation. Margaret agreeing to the shower is not the measure of success.";

const MOMENT_ERRORS = {
  turn_limit: "This session has used all of its turns, so that moment cannot be tried again.",
  rate_limited: "Too many messages have been sent in a short time. Wait a minute, then try again.",
  closed: "That moment can no longer be tried again, but your feedback is still here.",
};
const CLOSED = new Set(["session_not_found", "session_ended", "retry_unavailable"]);

export const momentError = (code) =>
  CLOSED.has(code)
    ? MOMENT_ERRORS.closed
    : (MOMENT_ERRORS[code] ?? "We could not go back to that moment. Check your connection, then try again.");

/** Whether an error means the moment is gone for good. */
export const momentGone = (code) => CLOSED.has(code) || code === "turn_limit";

/** The change in trust, in words. */
export const trustChange = ({ trustBefore, trustAfter }) => {
  const [from, to] = [trustBefore, trustAfter].map(Math.round);
  if (from === to) return `Her trust stayed at ${to}.`;
  return `Her trust went ${to > from ? "up" : "down"} by ${Math.abs(to - from)}, from ${from} to ${to}.`;
};

export const LOST = {
  session_not_found: {
    title: "This session is no longer available",
    text: "The practice server may have restarted. Sessions are not saved, so you will need to start again.",
  },
  session_ended: {
    title: "This session has already ended",
    text: "Its feedback can no longer be shown here. You can start a new conversation.",
  },
};
