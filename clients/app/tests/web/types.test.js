// The browser's types (web/types.js) are held to the sample recordings, which the
// app's own models are held to as well: each file is written out as a literal of
// its type, and TypeScript checks it, a field too many or too few included.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import {
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { dirname, join, relative } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const APP = join(dirname(fileURLToPath(import.meta.url)), "../..");
const SAMPLES = join(APP, "src/slm_ocr_app/samples");
const TSC = join(APP, "node_modules/typescript/bin/tsc");

/** @returns {[string, string][]} Each file of the samples and the type it is. */
function samples() {
  return readdirSync(SAMPLES, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .flatMap(({ name }) => {
      const folder = join(SAMPLES, name);
      /** @type {[string, string][]} */
      const files = [[join(folder, "document.json"), "DocumentShape"]];
      for (const page of readdirSync(join(folder, "pages"))) {
        if (page.endsWith(".json"))
          files.push([join(folder, "pages", page), "PageShape"]);
      }
      if (readdirSync(folder).includes("corrections.json"))
        files.push([join(folder, "corrections.json"), "CorrectionsFile"]);
      return files;
    });
}

/** What TypeScript says of the values, each given its type.
 * @param {[string, string][]} values A JSON text and a type's name. */
function check(values) {
  mkdirSync(join(APP, "test-results"), { recursive: true });
  const folder = mkdtempSync(join(APP, "test-results/types-"));
  try {
    const types = relative(folder, join(APP, "src/slm_ocr_app/web/types.js"));
    const source = values.map(
      ([json, type], at) =>
        `export const value${at}: import("./${types}").${type} = ${json};`,
    );
    writeFileSync(join(folder, "values.ts"), source.join("\n"));
    writeFileSync(
      join(folder, "tsconfig.json"),
      JSON.stringify({
        extends: relative(folder, join(APP, "tsconfig.json")),
        include: ["values.ts"],
        exclude: [],
      }),
    );
    const run = spawnSync(process.execPath, [TSC, "-p", folder], { cwd: APP });
    return { status: run.status, said: String(run.stdout) };
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
}

test("every file of every sample is of the browser's types", () => {
  const files = samples();
  assert.ok(files.length > 12);

  const { status, said } = check(
    files.map(([path, type]) => [readFileSync(path, "utf8"), type]),
  );

  assert.equal(status, 0, said);
});

test("a value of another shape is not", () => {
  const element = `{"id": "a", "type": "paragraph", "box": [0, 0, 1, 1],
    "status": "succeeded", "blocks": [], "colour": "red"}`;
  const page = `{"number": 1, "elements": [${element}], "findings": []}`;

  const { status, said } = check([[page, "PageShape"]]);

  assert.notEqual(status, 0);
  assert.match(said, /colour/);
});
