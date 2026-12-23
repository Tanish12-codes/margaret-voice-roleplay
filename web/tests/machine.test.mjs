import assert from "node:assert/strict";
import { test } from "node:test";

import { TRANSITIONS, createMachine } from "../js/machine.js";

const at = (...events) => {
  const machine = createMachine();
  events.forEach((event) => assert.ok(machine.send(event), `${event} from ${machine.phase}`));
  return machine;
};

test("every transition leads to a phase that exists", () => {
  Object.values(TRANSITIONS)
    .flatMap(Object.values)
    .forEach((phase) => assert.ok(phase in TRANSITIONS, phase));
});

test("a second click on Start is refused", () => {
  assert.equal(at("begin").send("begin"), false);
});

test("the student cannot record or send while Margaret speaks or thinks", () => {
  const speaking = at("begin", "speak");
  const thinking = at("begin", "speak", "spoken", "send");
  for (const machine of [speaking, thinking]) {
    assert.equal(machine.send("record"), false);
    assert.equal(machine.send("send"), false);
  }
});

test("only an explicit retry can replace a turn that is waiting", () => {
  const thinking = at("begin", "speak", "spoken", "send");
  assert.ok(thinking.send("retry"));
  assert.equal(thinking.phase, "thinking");
  assert.equal(at("begin", "speak", "spoken").send("retry"), false);
});

test("while paused, the only ways out are resuming and ending", () => {
  assert.deepEqual(Object.keys(TRANSITIONS.paused).sort(), ["finish", "resume"]);
});

test("the session can be ended from every phase that has one", () => {
  for (const phase of ["ready", "listening", "thinking", "speaking", "paused", "resuming"]) {
    assert.equal(TRANSITIONS[phase].finish, "ending", phase);
  }
});
