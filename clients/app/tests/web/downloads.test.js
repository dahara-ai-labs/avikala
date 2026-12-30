// What the screen that a document is taken away from offers (14.9): which files,
// by which address, and under which name they are saved.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  addressOf,
  formats,
  leftOut,
  nameOf,
  offerable,
} from "../../src/avikala_app/web/downloads/model.js";

const offer = (changes, left, tables) => ({
  changes,
  left,
  tables,
  changed: [],
  read: [],
});

const kinds = (found, asRead = false) => formats(found, asRead).map((one) => one.kind);

test("only what is there is offered", () => {
  assert.deepEqual(kinds(offer(0, 0, 2)), ["xlsx", "csv", "markdown", "json"]);
  // With no table there is no Excel file and no CSV file.
  assert.deepEqual(kinds(offer(0, 0, 0)), ["markdown", "json"]);
});

test("the corrections are a second file beside the JSON, once there are any", () => {
  const json = (found) => formats(found, false).find((one) => one.kind === "json");

  assert.equal(json(offer(0, 0, 1)).second, undefined);
  assert.deepEqual(json(offer(1, 0, 1)).second, {
    kind: "corrections",
    words: "Your changes",
  });
  // An answer of "right as read" is a person's too.
  assert.equal(json(offer(0, 2, 1)).second.words, "Your answers");
  // Also beside the file as read: it is their own.
  assert.equal(formats(offer(1, 0, 0), true).at(-1).second.kind, "corrections");
});

test("an address asks for what is as read, and says what is not saved", () => {
  const id = "a b/c";
  assert.equal(
    addressOf(id, "xlsx", { asRead: false, unsaved: false }),
    "/api/documents/a%20b%2Fc/downloads/xlsx",
  );
  assert.equal(
    addressOf(id, "markdown", { asRead: true, unsaved: true }),
    "/api/documents/a%20b%2Fc/downloads/markdown?as_read=1&unsaved=1",
  );
  // The result as read is as read, whatever was chosen.
  assert.equal(
    addressOf("x", "json", { asRead: true, unsaved: false }),
    "/api/documents/x/downloads/json",
  );
  assert.equal(
    addressOf("x", undefined, { asRead: false, unsaved: true }),
    "/api/documents/x/downloads?unsaved=1",
  );
});

test("a file is saved under the name the app gives it", () => {
  const header = (name) =>
    `attachment; filename="x"; filename*=UTF-8''${encodeURIComponent(name)}`;

  assert.equal(nameOf(header("বাংলা scan (as read).md"), "md"), "বাংলা scan (as read).md");
  assert.equal(nameOf(null, "markdown"), "document.md");
  assert.equal(nameOf("attachment", "xlsx"), "document.xlsx");
  // What cannot be read is not guessed at.
  assert.equal(nameOf("attachment; filename*=UTF-8''%E0%A4", "csv"), "document.zip");
});

test("nothing is offered of a document that is being read, or was not opened", () => {
  const of = (state, pages = 1) => offerable({ state, pages: Array(pages).fill({}) });

  for (const state of ["waiting", "opening", "reading"]) assert.equal(of(state), false);
  for (const state of ["finished", "stopped", "failed"]) assert.equal(of(state), true);
  assert.equal(of("failed", 0), false);
});

test("a file that cannot hold the tables is not offered", () => {
  const found = { ...offer(0, 0, 3), no_excel: "there are too many" };

  assert.deepEqual(kinds(found), ["csv", "markdown", "json"]);
  assert.deepEqual(kinds({ ...found, no_csv: "too many" }), ["markdown", "json"]);
});

test("the pictures are offered only where there are some, with how many", () => {
  const found = { ...offer(0, 0, 0), pictures: 5 };
  assert.deepEqual(kinds(found), ["markdown", "markdown_pictures", "pictures", "json"]);
  assert.deepEqual(kinds({ ...offer(0, 0, 0), pictures: 0 }), ["markdown", "json"]);
  const of = (count) =>
    formats({ ...found, pictures: count }, false).find(
      (one) => one.kind === "pictures",
    );
  assert.equal(of(5).words, "5 pictures, cut from the pages, in one zip.");
  assert.equal(of(1).words, "1 picture, cut from its page, in one zip.");
  assert.equal(of(1200).words, "1,200 pictures, cut from the pages, in one zip.");
  // Where not all may fit, the row promises none that may not.
  const [, , noted] = formats({ ...found, pictures: 100, pictures_note: "…" }, false);
  assert.equal(noted.words, "Up to 100 pictures, cut from the pages, in one zip.");
});

test("what a zip of pictures leaves out is said with why", () => {
  const header = (saved, of, not) =>
    encodeURIComponent(JSON.stringify({ saved, of, not }));
  assert.equal(leftOut(null), "");
  assert.equal(leftOut("not what was sent"), "");
  assert.equal(leftOut(header(3, 3, {})), "");
  assert.equal(
    leftOut(header(200, 210, { "the page has more than 100 figures": 10 })),
    "200 of 210 pictures. Not in it: 10 (the page has more than 100 figures).",
  );
  assert.equal(
    leftOut(header(1, 1204, { "there was not the time for it": 1200, other: 3 })),
    "1 of 1,204 pictures. Not in it: 1,200 (there was not the time for it), 3 (other).",
  );
});

test("a zip of pictures is asked for as read where that is chosen", () => {
  assert.equal(
    addressOf("x", "markdown_pictures", { asRead: true, unsaved: false }),
    "/api/documents/x/downloads/markdown_pictures?as_read=1",
  );
});
