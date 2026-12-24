// Renders the conversation model into the page and turns input into actions.
// All text goes in through textContent, never as HTML.

import { shouldConfirmLeaving } from "./conversation.js";
import { feedbackLead, trustChange } from "./copy.js";

const VIEW_FOR = {
  start: "start",
  starting: "start",
  ready: "conversation",
  listening: "conversation",
  thinking: "conversation",
  speaking: "conversation",
  paused: "trainer",
  resuming: "trainer",
  ending: "interlude",
  endFailed: "interlude",
  lost: "interlude",
  feedback: "feedback",
  compared: "comparison",
};

// Going back to a moment happens on whichever page the student asked from.
const viewFor = ({ phase, comparison }) =>
  phase === "reopening" ? (comparison ? "comparison" : "feedback") : VIEW_FOR[phase];

const TITLES = {
  start: "Practise a care conversation",
  conversation: "Talking with Margaret",
  trainer: "Role-play paused",
  interlude: "One moment",
  feedback: "Your feedback",
  comparison: "Your two attempts",
};

const SPEAKER_NAMES = { student: "You", margaret: "Margaret", system: "Practice note" };

const AREAS = { communication: "Communication", consent: "Consent", dignity: "Dignity" };

const TIMING_LABELS = {
  stt: "Speech to text",
  classify: "Reading your tone",
  reply: "Writing the reply",
  tts: "Creating the voice",
  total: "Total",
};

const $ = (id) => document.getElementById(id);

// The meter redraws many times a second, so nothing is written unless it changed.
function setText(node, value) {
  if (node.textContent !== value) node.textContent = value;
}

function setData(node, key, value) {
  if (node.dataset[key] !== value) node.dataset[key] = value;
}

function setHidden(node, hidden) {
  if (node.hidden !== hidden) node.hidden = hidden;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// The browser words this prompt itself.
const confirmLeaving = (event) => event.preventDefault();

const capitalise = (word) => word[0].toUpperCase() + word.slice(1);
const dollars = (value) => `US$${value.toFixed(4)}`;

function talkCopy(model) {
  const touch = matchMedia("(hover: none)").matches;
  if (model.phase === "listening") {
    return ["Listening to you", "Let go when you have finished."];
  }
  if (model.phase === "thinking") {
    return [
      "Margaret is thinking",
      model.slow ? "She is taking a little longer this time." : "Give her a moment.",
    ];
  }
  if (model.phase === "speaking") {
    return ["Margaret is speaking", "You can talk when she has finished."];
  }
  if (model.arming) return ["Opening the microphone", "Allow it if your browser asks."];
  if (model.mic.status === "unavailable") {
    return ["Microphone is off", "Type below, or press the button to try it again."];
  }
  return [
    "Your turn. Hold to talk",
    touch
      ? "Press and hold the button while you speak, for up to a minute."
      : "Hold the button or the spacebar while you speak, for up to a minute.",
  ];
}

export function createView() {
  const views = Object.fromEntries(Object.keys(TITLES).map((name) => [name, $(`view-${name}`)]));
  const talk = $("talk");
  const input = $("message");
  const rows = new Map(); // Transcript rows by entry id.
  let actions = null;
  let model = null;
  let shown = "start";
  let shownFeedback = null;
  let shownPaused = false;
  let wasRetrying = false;
  let appliedDraft = null;

  // The illustration appears twice but is written once.
  document.querySelectorAll("[data-scene]").forEach((slot) => {
    slot.append($("margaret-scene").content.cloneNode(true));
  });
  const scene = $("scene");

  function show(name) {
    if (name === shown) return;
    shown = name;
    Object.entries(views).forEach(([key, node]) => setHidden(node, key !== name));
    document.body.dataset.view = name;
    document.title = `${TITLES[name]} | Margaret`;
    scrollTo(0, 0);
    if (name === "conversation") talk.focus({ preventScroll: true });
    else views[name].querySelector("h1").focus({ preventScroll: true });
  }

  function renderNotice(node, notice) {
    setHidden(node, !notice);
    setText(node.querySelector("p"), notice?.text ?? "");
    const button = node.querySelector("button");
    if (!button) return;
    setHidden(button, !notice?.action);
    setText(button, notice?.action?.label ?? "");
  }

  function renderTranscript(entries) {
    const list = $("transcript");
    const ids = new Set(entries.map((item) => item.id));
    let changed = false;
    rows.forEach((row, id) => {
      if (ids.has(id)) return;
      row.remove();
      rows.delete(id);
    });
    entries.forEach((item) => {
      if (rows.has(item.id)) return;
      const row = element("li", `line line-${item.speaker}`);
      if (item.pending) row.classList.add("is-pending");
      row.append(element("span", "line-who", SPEAKER_NAMES[item.speaker]), element("p", "", item.text));
      rows.set(item.id, row);
      list.append(row);
      changed = true;
    });
    if (changed) list.scrollTop = list.scrollHeight;
  }

  function renderInsight(insight) {
    if (!insight) return;
    const { state, timings, cost } = insight;
    setText($("insight-trust"), `${Math.round(state.trust)} out of 100`);
    $("insight-meter").value = state.trust;
    setText($("insight-mood"), capitalise(state.mood));
    setText($("insight-tone"), capitalise(state.tone));
    setText($("insight-cost"), dollars(cost));
    Object.keys(TIMING_LABELS).forEach((key) => {
      setText($(`timing-${key}`), `${Math.round(timings[key]).toLocaleString("en-AU")} ms`);
    });
  }

  function renderFeedback(feedback, wasPaused) {
    if (feedback === shownFeedback && wasPaused === shownPaused) return;
    shownFeedback = feedback;
    shownPaused = wasPaused;
    if (!feedback) return;
    $("feedback-cards").replaceChildren(
      ...Object.entries(AREAS).map(([key, title]) => {
        const { strength, improvement, quote } = feedback[key];
        const card = element("article", "card");
        card.append(element("h2", "", title));
        const points = element("div", "card-points");
        const point = (label, text, kind) => {
          const block = element("div", `point point-${kind}`);
          block.append(element("h3", "", label), element("p", "", text));
          return block;
        };
        points.append(
          point("What went well", strength, "strength"),
          point(wasPaused ? "When you are ready" : "To try next time", improvement, "improvement"),
        );
        card.append(points);
        if (quote) {
          const figure = element("figure", "quote");
          figure.append(element("figcaption", "", "You said"), element("blockquote", "", quote));
          card.append(figure);
        }
        return card;
      }),
    );
  }

  /** What was said, and what it did to her trust. */
  function renderAttempt(prefix, attempt, before = null) {
    const lines = [
      ["margaret", "Margaret had said", before],
      ["student", "You said", attempt.studentText],
      ["margaret", "Margaret replied", attempt.replyText],
    ].filter(([, , text]) => text);
    const list = $(`${prefix}-lines`);
    const wanted = lines.map(([, label, text]) => label + text).join("");
    if (list.textContent !== wanted) {
      list.replaceChildren(
        ...lines.map(([speaker, label, text]) => {
          const line = element("div", `exchange-${speaker}`);
          line.append(element("dt", "", label), element("dd", "", text));
          return line;
        }),
      );
    }
    setText($(`${prefix}-trust`), trustChange(attempt));
  }

  /** The button that goes back. If it leaves while focused, focus moves on. */
  function renderOffer(button, canRetry, label, next) {
    const busy = model.phase === "reopening";
    setText(button, busy ? "Going back…" : label);
    button.setAttribute("aria-disabled", String(busy));
    const hadFocus = document.activeElement === button;
    setHidden(button, !canRetry);
    if (hadFocus && !canRetry) next.focus();
  }

  function renderMoment() {
    const { keyMoment, notice } = model;
    setHidden($("moment"), !keyMoment);
    if (!keyMoment) return;
    renderAttempt("moment", keyMoment, keyMoment.margaretBefore);
    renderNotice($("moment-notice"), notice);
    renderOffer($("moment-try"), keyMoment.canRetry, "Try that moment again", $("moment-title"));
  }

  function renderComparison() {
    const { comparison, notice, wasPaused } = model;
    setText($("comparison-note"), comparison.note ?? "");
    setHidden($("comparison-trainer"), !wasPaused);
    renderAttempt("first", comparison.first);
    renderAttempt("second", comparison.second);
    renderNotice($("comparison-notice"), notice);
    renderOffer($("comparison-try"), comparison.canRetry, "Have another try", $("comparison-finish"));
    $("comparison-finish").setAttribute("aria-disabled", String(model.phase === "reopening"));
  }

  function renderInterlude() {
    const { phase, lost } = model;
    const [title, text] =
      phase === "lost"
        ? [lost.title, lost.text]
        : phase === "endFailed"
          ? [
              "Your feedback did not come through",
              "The conversation has stopped. You can ask for the feedback again, or start over without it.",
            ]
          : model.wasPaused
            ? ["The role-play has ended", "One moment. You can leave this page whenever you like."]
            : model.feedback
              ? ["Going back to your feedback", "One moment."]
              : ["Preparing your feedback", "Looking back over what you said to Margaret."];
    setText($("interlude-title"), title);
    setText($("interlude-text"), text);
    setHidden($("interlude-wait"), phase !== "ending");
    setHidden($("interlude-retry"), phase !== "endFailed");
    setHidden($("interlude-restart"), phase === "ending");
  }

  function renderStart() {
    const { phase, mic } = model;
    const busy = phase === "starting";
    setText($("start"), busy ? "Starting…" : "Start the conversation");
    $("start").setAttribute("aria-disabled", String(busy));
    const labels = {
      unknown: "Allow microphone",
      asking: "Waiting for your browser…",
      ready: "Microphone is ready",
      unavailable: "Try the microphone again",
    };
    setText($("allow-mic-label"), labels[mic.status]);
    setData($("allow-mic"), "status", mic.status);
    $("allow-mic").setAttribute("aria-disabled", String(["asking", "ready"].includes(mic.status)));
    setText(
      $("mic-help"),
      mic.message || "No microphone? You can start anyway and type your side of the conversation.",
    );
    renderNotice($("start-notice"), model.notice);
    const asked = $("access").hidden && model.codeNeeded;
    setHidden($("access"), !model.codeNeeded);
    if (asked) $("access-code").focus();
  }

  function renderConversation() {
    const { phase, arming, mic, insight } = model;
    const state = phase === "ready" && arming ? "arming" : phase;
    setData(talk, "state", state);
    setData(talk, "mic", mic.status);
    setData(talk, "ending", String(model.secondsLeft !== null));
    talk.setAttribute("aria-disabled", String(phase === "thinking" || phase === "speaking"));
    talk.setAttribute("aria-pressed", String(phase === "listening"));
    talk.style.setProperty("--level", model.level.toFixed(2));
    const [label, hint] = talkCopy(model);
    setText($("talk-label"), label);
    setText($("talk-hint"), hint);
    // Hidden from screen readers, which would talk over the student. The limit
    // is given in advance instead, in the hint for their turn.
    const left = model.secondsLeft;
    setHidden($("talk-countdown"), left === null);
    setText($("talk-countdown"), `Sending in ${left} second${left === 1 ? "" : "s"}`);

    // Not announced while recording, or a screen reader would talk over the student.
    const { retrying } = model;
    const turn = retrying ? `${label}. Margaret had said: ${model.caption}` : label;
    const announced = { ready: turn, thinking: model.slow ? hint : label }[phase];
    if (announced) setText($("announcer"), arming ? "" : announced);

    setData(scene, "mood", insight?.state.mood ?? "calm");
    setData(scene, "speaking", String(phase === "speaking"));
    setText($("caption"), model.caption);
    $("send").setAttribute("aria-disabled", String(phase !== "ready" || arming));

    // Words left in the box belong to the conversation that has ended.
    if (retrying && !wasRetrying) input.value = "";
    wasRetrying = retrying;
    setText($("conversation-title"), retrying ? "One more try" : "Talking with Margaret");
    setHidden($("moment-hint"), !retrying || phase === "speaking");
    setHidden($("end"), retrying);
    setHidden($("leave-moment"), !retrying);
    setText($("leave-moment"), model.comparison ? "See both attempts" : "Back to feedback");

    renderTranscript(model.entries);
    renderInsight(insight);
    renderNotice($("notice"), model.notice);

    // Text goes back into the box if sending failed, and leaves once it is sent.
    if (model.draft && model.draft !== appliedDraft && !input.value) input.value = model.draft;
    appliedDraft = model.draft;
    const pending = model.entries.find((item) => item.pending);
    if (pending && input.value.trim() === pending.text) input.value = "";
  }

  function render(next) {
    model = next;
    // Listening only when needed keeps the browser's back and forward cache working.
    const guard = shouldConfirmLeaving(model) ? addEventListener : removeEventListener;
    guard("beforeunload", confirmLeaving);
    const name = viewFor(model);
    if (name === "start") renderStart();
    if (name === "conversation") renderConversation();
    if (name === "trainer") {
      setText($("trainer-text"), model.trainerText);
      const busy = model.phase === "resuming";
      setText($("resume"), busy ? "Resuming…" : "Resume");
      $("resume").setAttribute("aria-disabled", String(busy));
      renderNotice($("trainer-notice"), model.notice);
    }
    if (name === "interlude") renderInterlude();
    if (name === "comparison") renderComparison();
    if (name === "feedback") {
      renderFeedback(model.feedback, model.wasPaused);
      setText($("feedback-lead"), feedbackLead(model.wasPaused));
      setHidden($("feedback-trainer"), !model.wasPaused);
      renderMoment();
      setText($("feedback-cost"), `Session cost: ${dollars(model.insight.cost)}`);
    }
    if (name === "start") {
      rows.forEach((row) => row.remove());
      rows.clear();
      shownFeedback = null;
    }
    if (!model.retrying) wasRetrying = false;
    show(name);
  }

  // ---- Input -------------------------------------------------------------

  function bindTalk() {
    talk.addEventListener("pointerdown", (event) => {
      if (!event.isPrimary || event.button !== 0) return;
      try {
        talk.setPointerCapture(event.pointerId); // Sliding off must not cut the student short.
      } catch {
        // The pointer has already gone. The release events below still arrive.
      }
      actions.pressTalk();
    });
    ["pointerup", "pointercancel", "lostpointercapture"].forEach((type) =>
      talk.addEventListener(type, () => actions.releaseTalk()),
    );
    talk.addEventListener("contextmenu", (event) => event.preventDefault());
    // Screen readers, switch devices and Enter send a click with no pointer.
    // They cannot hold, so for them the button starts and then stops.
    talk.addEventListener("click", (event) => {
      if (event.detail !== 0) return;
      if (model.phase === "listening") actions.releaseTalk();
      else actions.pressTalk();
    });

    // Space talks from anywhere except controls that need the key themselves.
    const ownsSpace = (target) =>
      target instanceof Element &&
      target !== talk &&
      target.closest("input, textarea, select, button, a, summary, [contenteditable]");
    let spaceHeld = false;
    addEventListener("keydown", (event) => {
      if (event.code !== "Space" || shown !== "conversation" || ownsSpace(event.target)) return;
      event.preventDefault();
      if (event.repeat || event.ctrlKey || event.altKey || event.metaKey) return;
      spaceHeld = true;
      actions.pressTalk();
    });
    addEventListener("keyup", (event) => {
      if (event.code !== "Space" || !spaceHeld) return;
      event.preventDefault();
      spaceHeld = false;
      actions.releaseTalk();
    });
    const leave = () => {
      spaceHeld = false;
      actions.abandonTalk();
    };
    addEventListener("blur", leave);
    document.addEventListener("visibilitychange", () => document.hidden && leave());
  }

  function bind(handlers) {
    actions = handlers;
    const click = (id, handler) =>
      $(id).addEventListener("click", (event) => {
        if (event.currentTarget.getAttribute("aria-disabled") !== "true") handler();
      });
    click("allow-mic", () => actions.allowMic());
    const begin = () => actions.begin($("access-code").value);
    click("start", begin);
    $("access").addEventListener("submit", (event) => {
      event.preventDefault();
      begin();
    });
    click("end", () => actions.finish());
    click("resume", () => actions.resume());
    click("trainer-end", () => actions.finish());
    click("interlude-retry", () => actions.finish());
    click("interlude-restart", () => actions.restart());
    click("restart", () => actions.restart());
    click("moment-try", () => actions.tryMoment());
    click("comparison-try", () => actions.tryMoment());
    click("comparison-finish", () => actions.finish());
    click("leave-moment", () => actions.leaveMoment());
    click("notice-action", () => {
      model.notice?.action?.run();
      talk.focus({ preventScroll: true });
    });
    $("composer").addEventListener("submit", (event) => {
      event.preventDefault();
      if (actions.sendText(input.value)) input.value = "";
    });
    $("insight-toggle").addEventListener("change", (event) => {
      document.body.dataset.insight = String(event.target.checked);
      $("transcript").scrollTop = $("transcript").scrollHeight; // The panel changed its height.
    });
    addEventListener("pagehide", () => actions.dispose());
    bindTalk();
  }

  return { render, bind };
}
