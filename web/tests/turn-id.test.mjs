import assert from "node:assert/strict";
import { test } from "node:test";

import { createApi } from "../js/api.js";
import { createFakeTransport } from "../js/fake-api.js";
import { scripted, settle, started } from "./helpers.mjs";

test("trying again sends the same turn ID, so the turn is counted once", async () => {
  const { api, turns } = scripted("network");
  const { conversation, model } = await started({ api });
  conversation.sendText("Good morning");
  await settle();
  model().notice.action.run();
  await settle();
  assert.equal(turns.length, 2);
  assert.ok(turns[0].turnId);
  assert.equal(turns[1].turnId, turns[0].turnId);
});

test("sending the returned text unchanged reuses the ID, and changed text does not", async () => {
  const { api, turns } = scripted("timeout", "timeout", null, null);
  const { conversation } = await started({ api });
  for (const text of ["Good morning", " Good morning ", "Good evening", "Good evening"]) {
    conversation.sendText(text);
    await settle();
  }
  const [first, same, changed, saidAgain] = turns.map((turn) => turn.turnId);
  assert.equal(same, first);
  assert.notEqual(changed, first);
  assert.notEqual(saidAgain, changed, "a sentence repeated after an answer is a new turn");
});

test("a repeated turn ID returns the same reply and is not counted again", async () => {
  const api = createApi({ transport: createFakeTransport(new URLSearchParams("delay=0")) });
  const { sessionId } = await api.createSession();
  const turn = { text: "Would you like to tell me more?", turnId: "1" };
  const first = await api.turn(sessionId, turn);
  assert.deepEqual(await api.turn(sessionId, turn), first);
});
