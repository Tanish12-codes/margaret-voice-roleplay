import assert from "node:assert/strict";
import { test } from "node:test";

import { feedbackLead } from "../js/copy.js";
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

test("after a pause for distress, nothing pushes the student towards another go", () => {
  assert.doesNotMatch(feedbackLead(true), /next|again|try/i);
  assert.match(feedbackLead(false), /next conversation/);
});

test("after a pause, the lead does not promise what the feedback will leave out", () => {
  // A student who resumed and carried on gets ordinary suggestions.
  assert.doesNotMatch(feedbackLead(true), /will not|won't|nothing/i);
  assert.match(feedbackLead(true), /no need to read this/i);
});
