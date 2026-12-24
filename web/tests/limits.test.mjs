import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiError, createApi } from "../js/api.js";
import { createFakeTransport } from "../js/fake-api.js";
import { page, scripted, settle, started } from "./helpers.mjs";

const code = (expected) => (error) => error.code === expected;

test("the code field appears only once the server asks, and the code is sent", async () => {
  const api = createApi({
    transport: createFakeTransport(new URLSearchParams("delay=0&code=tea")),
  });
  const { conversation, model } = page({ api });
  conversation.refresh();
  assert.equal(model().codeNeeded, false);
  conversation.begin("");
  await settle();
  assert.equal(model().phase, "start");
  assert.equal(model().codeNeeded, true);
  assert.match(model().notice.text, /Enter the access code/);
  conversation.begin("coffee");
  await settle();
  assert.match(model().notice.text, /did not work/);
  conversation.begin(" tea ");
  await settle();
  assert.equal(model().phase, "ready");
});

test("too many new sessions says to come back later, as that limit is hourly", async () => {
  const api = { createSession: async () => Promise.reject(new ApiError("rate_limited")) };
  const { conversation, model } = page({ api });
  conversation.begin();
  await settle();
  assert.match(model().notice.text, /try again later/i);
  assert.doesNotMatch(model().notice.text, /minute|connection/i);
});

test("limits on turns point to the trainer, and the last turn points to feedback", async () => {
  const { api } = scripted("rate_limited", "turn_limit");
  const { conversation, model } = await started({ api });
  conversation.sendText("Hello");
  await settle();
  assert.match(model().notice.text, /wait a minute.*trainer/i);
  assert.equal(model().draft, "Hello");
  conversation.sendText("Hello");
  await settle();
  assert.match(model().notice.text, /feedback.*trainer/i);
  model().notice.action.run();
  await settle();
  assert.equal(model().phase, "feedback");
});

test("a code that cannot be sent in a header is simply a wrong code", async () => {
  await assert.rejects(createApi().createSession({ accessCode: "th\u00e9 \u2615" }), code("access_code"));
});
