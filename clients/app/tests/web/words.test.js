// Nothing the app can say claims that something is correct (DESIGN.md): the word is
// nowhere in the interface's texts, nor in what the samples' checks say. Comments,
// which no one is shown, are left out.

import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

const APP = join(import.meta.dirname, "../..");

const files = (folder, ends) =>
  readdirSync(folder, { recursive: true, withFileTypes: true })
    .filter((one) => one.isFile() && ends.some((end) => one.name.endsWith(end)))
    .map((one) => join(one.parentPath, one.name))
    .filter((path) => !path.includes("/vendor/"));

/** A file without its comments. */
const said = (path) =>
  readFileSync(path, "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/^\s*\/\/.*$/gm, "");

test("no text of the app or of a sample says that anything is correct", () => {
  const all = [
    ...files(join(APP, "src/avikala_app/web"), [".js", ".html", ".css"]),
    ...files(join(APP, "src/avikala_app/samples"), [".json"]),
    // Its strings are the reasons of the app's own checks.
    join(APP, "src/avikala_app/findings.py"),
  ];
  assert.ok(all.length > 30, String(all.length));

  const found = all.filter((path) => /\bcorrect(ly|ness)?\b/i.test(said(path)));

  assert.deepEqual(found, []);
});
