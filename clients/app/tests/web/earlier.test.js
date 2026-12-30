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
    const label = values.findLast((value) => typeof value === "string");
    if (run && label && strings[0].startsWith("<button")) found.buttons.set(label, run);
    found.words.push(strings.join(" "));
    for (const value of values) read(value, found);
  } else if (typeof template === "string") found.words.push(template);
  return found;
}

const settle = () => new Promise((done) => setImmediate(done));

test("a list that the app could not close is still shown, and said to be", async () => {
  let status = 507;
  let closed = false;
  const send = async (_, init) => {
    if (init?.method === "POST") closed ||= status === 200;
    const listed = closed ? { readings: [], unread: [] } : LISTED;
    return {
      status: init?.method === "POST" ? status : 200,
      json: async () => listed,
    };
  };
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

test("what came after the list was shown is listed once that is closed", async () => {
  const later = {
    readings: [
      {
        ...LISTED.readings[0],
        result: "later",
        items: [
          {
            change: {
              place: { element: "p1-e1", block: 1 },
              read: "one",
              now: "two",
              at: "2026-11-15T00:00:00Z",
            },
            page: 2,
            part: "text",
          },
        ],
      },
    ],
    unread: [],
  };
  let listed = LISTED;
  const send = async (_, init) => {
    if (init?.method === "POST") listed = later;
    return { status: 200, json: async () => listed };
  };
  const list = earlier({ send, key: "k", id: "d", changed() {} });
  await list.load();

  read(list.view()).buttons.get("Close this list")();
  await settle();

  const words = read(list.view()).words.join(" ");
  assert.match(words, /Page 2/);
  assert.doesNotMatch(words, /a mark you left as read/);
});

test("a list that cannot be asked for again says so beside what it had", async () => {
  let status = 200;
  const send = async () => ({ status, json: async () => LISTED });
  const list = earlier({ send, key: "k", id: "d", changed() {} });
  await list.load();

  status = 500;
  await list.load();

  const shown = read(list.view());
  assert.match(shown.words.join(" "), /a mark you left as read/);
  assert.match(shown.words.join(" "), /could not be looked for/);
  status = 200;
  shown.buttons.get("Ask again")();
  await settle();
  assert.doesNotMatch(read(list.view()).words.join(" "), /could not be looked for/);
});

test("the list is folded to one line that says how many, and opened again", async () => {
  let posts = 0;
  const send = async (_, init) => {
    if (init?.method === "POST") posts += 1;
    return { status: 200, json: async () => LISTED };
  };
  const list = earlier({ send, key: "k", id: "d", changed() {} });
  await list.load();

  read(list.view()).buttons.get("Fold the list")();

  const folded = read(list.view());
  assert.doesNotMatch(folded.words.join(" "), /a mark you left as read/);
  assert.match(folded.words.join(" "), /1 change/);
  assert.deepEqual([...folded.buttons.keys()], ["Show them"]);

  folded.buttons.get("Show them")();

  const open = read(list.view());
  assert.match(open.words.join(" "), /a mark you left as read/);
  assert.ok(open.buttons.has("Close this list"));
  assert.equal(posts, 0, "folding closes nothing");
});

test("the folded line also says that a reading's changes cannot be read", async () => {
  const unread = [{ result: "sha256:3", path: "/kept/corrections.json" }];
  const send = async () => ({
    status: 200,
    json: async () => ({ ...LISTED, unread }),
  });
  const list = earlier({ send, key: "k", id: "d", changed() {} });
  await list.load();

  read(list.view()).buttons.get("Fold the list")();

  assert.match(
    read(list.view()).words.join(" "),
    /1 change of an earlier reading is not in this one, and those of one reading cannot be read\./,
  );
});

test("an answer about the whole document is not said to be of a page", async () => {
  const item = { change: { finding: "f1", looked_at: true, at: "" } };
  const listed = {
    readings: [{ ...LISTED.readings[0], items: [{ ...item, whole_document: true }] }],
    unread: [],
  };
  const send = async () => ({ status: 200, json: async () => listed });
  const list = earlier({ send, key: "k", id: "d", changed() {} });

  await list.load();

  const words = read(list.view()).words.join(" ");
  assert.match(words, /The whole document.*a mark you left as read/s);
  assert.doesNotMatch(words, /Page |page that is not known/);
});

test("a list that had no answer is asked for once more when looked at", async () => {
  // While the document is read there is none to give.
  let status = 404;
  let asked = 0;
  const send = async () => {
    asked += 1;
    return { status, json: async () => (status === 200 ? LISTED : {}) };
  };
  const list = earlier({ send, key: "k", id: "d", changed() {} });
  await list.load();
  assert.equal(read(list.view()).words.join(""), "");

  status = 200;
  list.lookAgain();
  await settle();
  assert.match(read(list.view()).words.join(" "), /a mark you left as read/);

  list.lookAgain();
  await settle();
  assert.equal(asked, 2, "one that was had is not asked for again");
});
