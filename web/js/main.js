// Puts the pieces together. Nothing else in web/ knows which API is in use.

import { createApi } from "./api.js";
import { createConversation } from "./conversation.js";
import { createPlayer } from "./player.js";
import { createRecorder } from "./recorder.js";
import { createView } from "./view.js";

const params = new URLSearchParams(location.search);
const isFake = params.get("fake") === "1";

let transport;
if (isFake) {
  const { createFakeTransport } = await import("./fake-api.js");
  transport = createFakeTransport(params);
  document.getElementById("fake-banner").hidden = false;
}

const api = createApi({ transport });
const view = createView();
const conversation = createConversation({
  api,
  recorder: createRecorder(),
  player: createPlayer(),
  onChange: view.render,
});

view.bind(conversation);
conversation.refresh();

api.health().catch(() => conversation.warnServerDown());
