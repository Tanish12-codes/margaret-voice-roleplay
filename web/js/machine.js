// The conversation as an explicit state machine.
//
// Every user action and server response goes through send(). An event that is
// not listed for the current phase is refused, which is how double clicks,
// recording over Margaret's voice and late replies are all ruled out in one
// place instead of with flags spread through the interface.

export const TRANSITIONS = Object.freeze({
  start: { begin: "starting" },
  starting: { speak: "speaking", pause: "paused", fail: "start" },
  ready: {
    record: "listening",
    send: "thinking",
    speak: "speaking",
    finish: "ending",
  },
  listening: { send: "thinking", cancel: "ready", finish: "ending" },
  thinking: {
    retry: "thinking",
    speak: "speaking",
    pause: "paused",
    fail: "ready",
    finish: "ending",
    keep: "feedback",
    lose: "lost",
  },
  speaking: { spoken: "ready", compare: "compared", finish: "ending" },
  paused: { resume: "resuming", finish: "ending" },
  resuming: {
    speak: "speaking",
    pause: "paused",
    fail: "paused",
    finish: "ending",
    keep: "feedback",
    lose: "lost",
  },
  ending: { done: "feedback", keep: "feedback", fail: "endFailed", lose: "lost" },
  endFailed: { finish: "ending", restart: "start" },
  feedback: { reopen: "reopening", restart: "start" },
  // Trying the key moment again: back into ready for one turn, then compared.
  // "keep" is how any of it falls back to the feedback the page already has.
  reopening: {
    open: "ready",
    pause: "paused",
    keep: "feedback",
    keepCompared: "compared",
    restart: "start",
  },
  compared: { reopen: "reopening", finish: "ending" },
  lost: { restart: "start" },
});

export function createMachine(initial = "start") {
  let phase = initial;
  return {
    get phase() {
      return phase;
    },
    can(event) {
      return Object.hasOwn(TRANSITIONS[phase], event);
    },
    /** Applies the event if it is allowed. Returns whether it was. */
    send(event) {
      if (!this.can(event)) return false;
      phase = TRANSITIONS[phase][event];
      return true;
    },
  };
}
