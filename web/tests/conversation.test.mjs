import assert from "node:assert/strict";
import { test } from "node:test";

import { settle, started } from "./helpers.mjs";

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
