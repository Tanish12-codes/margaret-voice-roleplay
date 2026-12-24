import assert from "node:assert/strict";

import { ApiError, createApi } from "../js/api.js";
import { createConversation } from "../js/conversation.js";
import { createFakeTransport } from "../js/fake-api.js";

export const settle = () => new Promise((resolve) => setTimeout(resolve, 20));

/** The real controller, with a silent player and no microphone. */
export function page({ api, recorder = {} } = {}) {
  let model;
  const player = { unlock() {}, stop() {}, play: async () => "played" };
  const conversation = createConversation({
    api: api ?? createApi({ transport: createFakeTransport(new URLSearchParams("delay=0")) }),
    recorder: { release() {}, cancel() {}, isOpen: () => true, ...recorder },
    player,
    onChange: (next) => (model = next),
  });
  return { conversation, player, model: () => model };
}

export async function started(options) {
  const it = page(options);
  it.conversation.begin();
  await settle();
  assert.equal(it.model().phase, "ready");
  return it;
}

/** An API whose turns do what the test says, recording what it was asked. */
export function scripted(...outcomes) {
  const fake = createApi({ transport: createFakeTransport(new URLSearchParams("delay=0")) });
  const turns = [];
  const turn = async (sessionId, payload, signal) => {
    turns.push(payload);
    const code = outcomes.shift();
    if (code) throw new ApiError(code);
    return fake.turn(sessionId, { text: "Hello" }, signal);
  };
  return { api: { ...fake, turn }, turns };
}
