import assert from "node:assert/strict";
import { test } from "node:test";

import { started } from "./helpers.mjs";

// The page shows the count but hides it from screen readers, which would
// otherwise talk over the student while they are being recorded.
test("the last ten seconds of a recording are counted down, then forgotten", async (t) => {
  const recorder = { start: async () => {}, stop: async () => ({ tooShort: true }) };
  const { conversation, model } = await started({ recorder });
  t.mock.timers.enable({ apis: ["setTimeout"] });
  await conversation.pressTalk();
  t.mock.timers.tick(49_000);
  assert.equal(model().secondsLeft, null);
  t.mock.timers.tick(1_000);
  assert.equal(model().secondsLeft, 10);
  for (let second = 0; second < 7; second += 1) t.mock.timers.tick(1_000);
  assert.equal(model().secondsLeft, 3);
  await conversation.releaseTalk();
  assert.equal(model().secondsLeft, null);
  t.mock.timers.tick(5_000);
  assert.equal(model().secondsLeft, null);
});
