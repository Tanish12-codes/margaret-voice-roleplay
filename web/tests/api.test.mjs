import assert from "node:assert/strict";
import { test } from "node:test";

import { createApi, parseReply } from "../js/api.js";
import { createFakeTransport } from "../js/fake-api.js";
import { pickFormat } from "../js/recorder.js";

const fakeApi = (query = "") =>
  createApi({ transport: createFakeTransport(new URLSearchParams(`delay=0&${query}`)) });

const respond = (body, status = 200) =>
  createApi({ transport: async () => new Response(body, { status }) });

const code = (expected) => (error) => error.code === expected;

test("every contract error code reaches the caller", async () => {
  for (const name of ["no_speech", "bad_audio", "provider_error", "session_paused", "session_ended", "session_not_found", "rate_limited", "turn_limit"]) {
    const api = fakeApi();
    const { sessionId } = await api.createSession();
    await assert.rejects(api.turn(sessionId, { text: `!${name}` }), code(name));
  }
});

test("distress pauses, rudeness does not, and a paused session can be ended", async () => {
  const api = fakeApi();
  const { sessionId } = await api.createSession();
  const rude = await api.turn(sessionId, { text: "Hurry up, you silly woman" });
  assert.equal(rude.status, "active");
  const paused = await api.turn(sessionId, { text: "I can't do this" });
  assert.equal(paused.status, "paused_distress");
  assert.equal(paused.speaker, "system");
  await assert.rejects(api.turn(sessionId, { text: "Hello" }), code("session_paused"));
  const { feedback } = await api.end(sessionId);
  assert.deepEqual(Object.keys(feedback), ["communication", "consent", "dignity"]);
});

test("a pause is never attributed to Margaret, even if the server says so", () => {
  const reply = parseReply({
    session_id: "a",
    reply_text: "Stop",
    speaker: "margaret",
    status: "paused_distress",
  });
  assert.equal(reply.speaker, "system");
});

test("responses that are not the contract become clear errors", async () => {
  await assert.rejects(respond("<html>Bad gateway</html>", 502).createSession(), code("unexpected"));
  await assert.rejects(respond("{}").createSession(), code("unexpected"));
  const offline = createApi({
    transport: async () => {
      throw new TypeError("Failed to fetch");
    },
  });
  await assert.rejects(offline.createSession(), code("network"));
});

test("a cancelled request is told apart from a failed one", async () => {
  const controller = new AbortController();
  const pending = createApi({ transport: createFakeTransport(new URLSearchParams("delay=5000")) }).createSession({ signal: controller.signal });
  controller.abort();
  await assert.rejects(pending, code("aborted"));
});

test("audio is uploaded with a file name that matches its type", async () => {
  let sent;
  const api = createApi({
    transport: async (_path, { body }) => {
      sent = body;
      return Response.json({ session_id: "a", reply_text: "Hello", speaker: "margaret" });
    },
  });
  await api.turn("a", { audio: new Blob(["x"], { type: "audio/mp4" }) });
  assert.equal(sent.get("audio").name, "turn.m4a");
  assert.equal(sent.has("text"), false);
});

test("the recorder falls back to MP4 where WebM is missing, as in older Safari", () => {
  assert.equal(pickFormat((type) => type === "audio/mp4"), "audio/mp4");
  assert.equal(pickFormat(() => false), "");
});

test("the turn ID and the access code travel in the form and a header, not the address", async () => {
  const calls = [];
  const api = createApi({
    transport: async (path, init) => {
      calls.push([path, init]);
      return Response.json({ session_id: "a", reply_text: "Hello", speaker: "margaret" });
    },
  });
  await api.createSession({ accessCode: "tea" });
  await api.createSession();
  await api.turn("a", { text: "Hello", turnId: "7" });
  assert.equal(calls[0][0], "/api/session");
  assert.equal(calls[0][1].headers["X-Access-Code"], "tea");
  assert.equal(calls[1][1].headers["X-Access-Code"], undefined);
  assert.equal(calls[2][1].body.get("turn_id"), "7");
});
