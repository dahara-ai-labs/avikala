// The list of an earlier reading's changes (14.8): it goes only when the app has
// closed it.

import assert from "node:assert/strict";
import { test } from "node:test";

globalThis.document = /** @type {Document} */ (
  /** @type {unknown} */ ({
    createTreeWalker: () => ({}),
    createComment: () => ({}),
  })
);
const { earlier } = await import("../../src/avikala_app/web/corrections/earlier.js");

const LISTED = {
  readings: [
    {
      result: `sha256:${"2".repeat(64)}`,
      revision: 2,
      items: [{ change: { finding: "f1", looked_at: true, at: "" }, page: 1 }],
    },
  ],
  unread: [],
};

/** The words and buttons of a template. */
function read(template, found = { words: [], buttons: new Map() }) {
  if (Array.isArray(template)) for (const one of template) read(one, found);
  else if (template?.strings) {
    const { strings, values } = template;
    const run = values.find((value) => typeof value === "function");
    const label = values.find((value) => typeof value === "string");
    if (run && label && strings[0].startsWith("<button")) found.buttons.set(label, run);
    found.words.push(strings.join(" "));
    for (const value of values) read(value, found);
  } else if (typeof template === "string") found.words.push(template);
  return found;
}

const settle = () => new Promise((done) => setImmediate(done));

test("a list that the app could not close is still shown, and said to be", async () => {
  let status = 507;
  const send = async (_, init) => ({
    status: init?.method === "POST" ? status : 200,
    json: async () => LISTED,
  });
  const list = earlier({ send, key: "k", id: "d", changed() {} });
  await list.load();

  read(list.view()).buttons.get("Close this list")();
  await settle();

  const shown = read(list.view());
  assert.match(shown.words.join(" "), /a mark you left as read/);
  assert.match(shown.words.join(" "), /could not be closed/);

  status = 200;
  shown.buttons.get("Close this list")();
  await settle();
  assert.equal(read(list.view()).words.join(""), "");
});
