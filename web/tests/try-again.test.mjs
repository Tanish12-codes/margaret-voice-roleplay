import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiError, createApi } from "../js/api.js";
import { createFakeTransport } from "../js/fake-api.js";
import { settle, started } from "./helpers.mjs";

const KIND = "Would you like to tell me more?";
const RUDE = "You have to shower right now.";
const RUSHED = "Quick, we are running late.";
const UPSET = "I'm panicking";

const fakeApi = (options = "") =>
  createApi({ transport: createFakeTransport(new URLSearchParams(`delay=0&${options}`)) });

/** Has the conversation, then ends it. */
async function ended(lines, { api = fakeApi() } = {}) {
  const it = await started({ api });
  it.say = async (text) => {
    it.conversation.sendText(text);
    await settle();
  };
  it.act = async (name) => {
    it.conversation[name]();
    await settle();
  };
  for (const line of lines) await it.say(line);
  await it.act("finish");
  assert.equal(it.model().phase, "feedback");
  return it;
}

/** As ended(), then back at the key moment with one turn to take. */
async function retrying(lines, options) {
  const it = await ended(lines, options);
  await it.act("tryMoment");
  assert.equal(it.model().phase, "ready");
  return it;
}

/** Wraps the fake so that a test can make one call fail. */
function failing() {
  const real = fakeApi();
  const fail = {}; // method name: code of the next failure
  const calls = [];
  const wrap = (name) => async (...args) => {
    calls.push([name, ...args]);
    const result = await real[name](...args);
    const code = fail[name];
    delete fail[name];
    if (code) throw new ApiError(code); // After the server did its part.
    return result;
  };
  const names = ["turn", "retry", "end", "resume"];
  const api = { ...real, ...Object.fromEntries(names.map((name) => [name, wrap(name)])) };
  return { api, fail, calls };
}

// ---- The key moment ------------------------------------------------------

test("with no drop in trust there is no key moment, and nothing to try again", async () => {
  const { model, act } = await ended([KIND, "Hello"]);
  assert.equal(model().keyMoment, null);
  await act("tryMoment");
  assert.equal(model().phase, "feedback");
});

test("with several drops, the key moment is the largest one", async () => {
  const { model } = await ended([KIND, RUSHED, RUDE, KIND]);
  const moment = model().keyMoment;
  assert.equal(moment.studentText, RUDE);
  assert.ok(moment.replyText);
  assert.ok(moment.trustAfter < moment.trustBefore);
  assert.equal(moment.canRetry, true);
});

test("a drop on the first turn goes back to Margaret's opening line, unspoken", async () => {
  const it = await ended([RUDE, KIND]);
  const opening = it.model().entries[0].text;
  await it.act("tryMoment");
  assert.equal(it.model().phase, "ready");
  assert.equal(it.model().caption, opening);
  assert.deepEqual(it.model().entries.map((item) => item.text), [opening]);
  assert.equal(it.model().insight.state.trust, it.model().keyMoment.trustBefore);
});

test("a session with no turns left shows the moment without the offer", async () => {
  const { model, act } = await ended([RUDE], { api: fakeApi("turns=1") });
  assert.equal(model().keyMoment.canRetry, false);
  await act("tryMoment");
  assert.equal(model().phase, "feedback");
});

test("a damaged key moment is left out, and the feedback still shown", async () => {
  const transport = createFakeTransport(new URLSearchParams("delay=0"));
  const api = createApi({
    transport: async (path, init) => {
      const response = await transport(path, init);
      if (path !== "/api/end") return response;
      return Response.json({ ...(await response.json()), key_moment: { student_text: RUDE } });
    },
  });
  const { model } = await ended([RUDE], { api });
  assert.equal(model().keyMoment, null);
  assert.ok(model().feedback.consent.strength);
});

// ---- The second attempt --------------------------------------------------

test("a better attempt is compared with the first, and can be tried again", async () => {
  const it = await retrying([RUDE]);
  await it.say(KIND);
  const { phase, comparison } = it.model();
  assert.equal(phase, "compared");
  assert.equal(comparison.first.studentText, RUDE);
  assert.equal(comparison.second.studentText, KIND);
  assert.ok(comparison.second.trustAfter > comparison.second.trustBefore);
  assert.ok(comparison.note);
  await it.act("tryMoment");
  assert.equal(it.model().phase, "ready");
  assert.equal(it.model().comparison, null);
});

test("a worse attempt is still compared, and finishing returns the same feedback", async () => {
  const it = await ended([RUSHED]);
  const before = it.model().feedback;
  await it.act("tryMoment");
  await it.say(RUDE);
  assert.equal(it.model().phase, "compared");
  assert.ok(it.model().comparison.second.trustAfter < it.model().comparison.first.trustAfter);
  await it.act("finish");
  assert.equal(it.model().phase, "feedback");
  assert.deepEqual(it.model().feedback, before);
  assert.equal(it.model().comparison, null);
});

test("a double click goes back once", async () => {
  const { api, calls } = failing();
  const it = await ended([RUDE], { api });
  it.conversation.tryMoment();
  it.conversation.tryMoment();
  await settle();
  assert.equal(calls.filter(([name]) => name === "retry").length, 1);
  assert.equal(it.model().phase, "ready");
});

test("the student can go back to the feedback without taking the turn", async () => {
  const it = await retrying([RUDE]);
  await it.act("leaveMoment");
  assert.equal(it.model().phase, "feedback");
  assert.equal(it.model().keyMoment.canRetry, true);
});

test("while Margaret is still speaking, the student can skip to the comparison", async () => {
  let speaking = false;
  const api = fakeApi();
  const it = await retrying([RUDE], { api });
  it.player.play = () => {
    speaking = true;
    return new Promise(() => {});
  };
  await it.say(KIND);
  assert.ok(speaking);
  assert.equal(it.model().phase, "speaking");
  await it.act("leaveMoment");
  assert.equal(it.model().phase, "compared");
});

// ---- When something goes wrong -------------------------------------------

test("a lost reply is sent again as the same turn, and compared once", async () => {
  const { api, fail, calls } = failing();
  const it = await retrying([RUDE], { api });
  fail.turn = "network";
  await it.say(KIND);
  assert.equal(it.model().phase, "ready");
  it.model().notice.action.run();
  await settle();
  assert.equal(it.model().phase, "compared");
  const ids = calls.filter(([name]) => name === "turn").map(([, , payload]) => payload.turnId);
  assert.equal(ids[1], ids[2]);
  assert.notEqual(ids[0], ids[1], "the retry is a new turn");
});

test("the same words in a later attempt are a new turn", async () => {
  const { api, fail, calls } = failing();
  const it = await retrying([RUDE], { api });
  fail.turn = "network";
  await it.say(KIND);
  await it.act("leaveMoment");
  await it.act("tryMoment");
  await it.say(KIND);
  const ids = calls.filter(([name]) => name === "turn").map(([, , payload]) => payload.turnId);
  assert.equal(new Set(ids).size, 3);
});

test("a session that expired before the retry keeps the feedback, without the offer", async () => {
  const it = await ended([RUDE, "!expire"]);
  await it.act("tryMoment");
  assert.equal(it.model().phase, "feedback");
  assert.ok(it.model().feedback);
  assert.equal(it.model().keyMoment.canRetry, false);
  assert.match(it.model().notice.text, /feedback is still here/);
});

test("a session that expires during the retry goes back to the feedback", async () => {
  const it = await retrying([RUDE]);
  await it.say("!session_not_found");
  assert.equal(it.model().phase, "feedback");
  assert.ok(it.model().feedback);
  assert.equal(it.model().keyMoment.canRetry, false);
});

test("a dropped connection leaves the offer in place, on the page the student was on", async () => {
  const { api, fail } = failing();
  const it = await ended([RUDE], { api });
  fail.retry = "network";
  await it.act("tryMoment");
  assert.equal(it.model().phase, "feedback");
  assert.equal(it.model().keyMoment.canRetry, true);
  await it.act("tryMoment");
  await it.say(KIND);
  fail.retry = "network";
  await it.act("tryMoment");
  assert.equal(it.model().phase, "compared");
  assert.ok(it.model().notice.text);
  fail.end = "network";
  await it.act("finish");
  assert.equal(it.model().phase, "feedback", "the page already has the feedback");
});

test("a refused retry says why, and withdraws the offer", async () => {
  for (const code of ["retry_unavailable", "turn_limit"]) {
    const { api, fail } = failing();
    const it = await ended([RUDE], { api });
    fail.retry = code;
    await it.act("tryMoment");
    assert.equal(it.model().phase, "feedback", code);
    assert.equal(it.model().keyMoment.canRetry, false, code);
    assert.ok(it.model().notice.text, code);
  }
});

// ---- Distress ------------------------------------------------------------

test("after any pause for distress, no key moment is shown", async () => {
  const it = await started({ api: fakeApi() });
  for (const line of [RUDE, UPSET]) {
    it.conversation.sendText(line);
    await settle();
  }
  assert.equal(it.model().phase, "paused");
  it.conversation.resume();
  await settle();
  it.conversation.finish();
  await settle();
  assert.equal(it.model().phase, "feedback");
  assert.equal(it.model().keyMoment, null);
});

test("the page withholds the moment after a pause even if the server sends one", async () => {
  const real = fakeApi();
  const moment = {
    margaretBefore: "", studentText: RUDE, replyText: "No.", trustBefore: 40, trustAfter: 26, canRetry: true,
  };
  const api = { ...real, end: async (...args) => ({ ...(await real.end(...args)), keyMoment: moment }) };
  const it = await started({ api });
  it.conversation.sendText(UPSET);
  await settle();
  it.conversation.finish();
  await settle();
  assert.equal(it.model().keyMoment, null);
});

test("distress in a retry pauses, resumes to the same turn, and ends the offer", async () => {
  const it = await retrying([RUDE]);
  await it.say(UPSET);
  assert.equal(it.model().phase, "paused");
  assert.equal(it.model().comparison, null);
  await it.act("resume");
  assert.equal(it.model().phase, "ready");
  await it.say(KIND);
  assert.equal(it.model().phase, "compared");
  assert.equal(it.model().comparison.canRetry, false);
  await it.act("tryMoment");
  assert.equal(it.model().phase, "compared");
  await it.act("finish");
  assert.equal(it.model().keyMoment, null);
  assert.equal(it.model().wasPaused, true);
});

test("ending from distress in a retry leaves without the moment, even offline", async () => {
  for (const code of [undefined, "network", "session_not_found"]) {
    const { api, fail } = failing();
    const it = await retrying([RUDE], { api });
    await it.say(UPSET);
    fail.end = code;
    await it.act("finish");
    assert.equal(it.model().phase, "feedback");
    assert.equal(it.model().keyMoment, null);
    assert.equal(it.model().notice, null);
  }
});
