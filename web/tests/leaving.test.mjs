import assert from "node:assert/strict";
import { test } from "node:test";

import { shouldConfirmLeaving } from "../js/conversation.js";

test("leaving is confirmed during a live session, and never when upset or finished", () => {
  const asks = (phase, wasPaused = false) => shouldConfirmLeaving({ phase, wasPaused });
  for (const phase of ["ready", "listening", "thinking", "speaking", "ending"]) {
    assert.equal(asks(phase), true, phase);
  }
  for (const phase of ["start", "starting", "paused", "resuming", "feedback", "lost", "endFailed"]) {
    assert.equal(asks(phase), false, phase);
  }
  assert.equal(asks("ending", true), false, "ending from the distress screen");
});
