import assert from "node:assert/strict";
import { test } from "node:test";

import { createApi } from "../js/api.js";
import { createConversation } from "../js/conversation.js";
import { createFakeTransport } from "../js/fake-api.js";

export const settle = () => new Promise((resolve) => setTimeout(resolve, 20));

/** The real controller, with a silent player and no microphone. */
export function page({ api, recorder = {} } = {}) {
  let model;
  const conversation = createConversation({
    api: api ?? createApi({ transport: createFakeTransport(new URLSearchParams("delay=0")) }),
    recorder: { release() {}, cancel() {}, isOpen: () => true, ...recorder },
    player: { unlock() {}, stop() {}, play: async () => "played" },
    onChange: (next) => (model = next),
  });
  return { conversation, model: () => model };
}

export async function started(options) {
  const it = page(options);
  it.conversation.begin();
  await settle();
  assert.equal(it.model().phase, "ready");
  return it;
}

test("when nobody could check a turn, the page points to the trainer and keeps the retry", async () => {
  const { conversation, model } = await started();
  conversation.sendText("!provider_error");
  await settle();
  assert.match(model().notice.text, /finding this hard/);
  assert.match(model().notice.text, /trainer/);
  assert.equal(model().notice.action.label, "Try again");
});

test("an unheard recording is not treated as an outage", async () => {
  const { conversation, model } = await started();
  conversation.sendText("!no_speech");
  await settle();
  assert.doesNotMatch(model().notice.text, /trainer/);
});
