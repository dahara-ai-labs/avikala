// Each file that is kept from a package is that package's, byte for byte, at the
// version the lock file holds (C324).

import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const APP = join(dirname(fileURLToPath(import.meta.url)), "../..");
const WEB = join(APP, "src/avikala_app/web");
const MODULES = join(APP, "node_modules");

const read = (path) => readFileSync(path);
const json = (path) => JSON.parse(read(path).toString());
const PACKAGE = json(join(APP, "package.json"));
const LOCK = json(join(APP, "package-lock.json"));

const REDACTION = ["redaction", "redaction-35", "redaction-50", "redaction-70"].map(
  (name) => `@fontsource/${name}`,
);
const ATKINSON = "@fontsource/atkinson-hyperlegible-next";

/** The files that are kept, as paths from `web/`. */
function kept() {
  return ["vendor", "fonts"].flatMap((folder) =>
    readdirSync(join(WEB, folder), { recursive: true, withFileTypes: true })
      .filter((entry) => entry.isFile())
      .map((entry) => relative(WEB, join(entry.parentPath, entry.name))),
  );
}

/** Where `path` comes from: each package file it has to be equal to. */
function sources(path) {
  const [folder, ...rest] = path.split("/");
  if (folder === "vendor") {
    const [name, file] = rest;
    // Temml keeps what a browser runs in its dist folder.
    return [file === "temml.mjs" ? `${name}/dist/${file}` : `${name}/${file}`];
  }
  const [file] = rest;
  if (file === "LICENSE-Redaction.txt") return REDACTION.map((p) => `${p}/LICENSE`);
  if (file === "LICENSE-Atkinson-Hyperlegible-Next.txt") return [`${ATKINSON}/LICENSE`];
  const font = file.match(/^(.+?)-(latin|latin-ext)-\d+-normal\.woff2$/);
  assert.ok(font, `a file of no known package: ${path}`);
  return [`@fontsource/${font[1]}/files/${file}`];
}

// What tells TypeScript the types of a vendored module; it is ours.
const SHIMS = {
  "vendor/lit-html/lit-html.d.ts": 'export * from "lit-html";\n',
  "vendor/temml/temml.d.mts": 'export { default } from "temml";\n',
};

test("every kept file is its package's", () => {
  const files = kept();
  assert.ok(files.length > 10);
  for (const path of files) {
    if (path in SHIMS) {
      assert.equal(read(join(WEB, path)).toString(), SHIMS[path], path);
      continue;
    }
    for (const source of sources(path)) {
      assert.ok(
        read(join(WEB, path)).equals(read(join(MODULES, source))),
        `${path} differs from ${source}`,
      );
    }
  }
});

test("NOTICE names each package at the version the lock holds", () => {
  const notice = read(join(APP, "../../NOTICE")).toString().replace(/\s+/g, " ");
  const version = (name) => LOCK.packages[`node_modules/${name}`].version;
  const [regular, ...cuts] = REDACTION;
  // The four cuts of the one typeface are named together, with one version.
  assert.deepEqual(new Set(cuts.map(version)), new Set([version(regular)]));
  const named = [
    `from ${regular}, ${cuts[0]}, ${cuts[1]} and ${cuts[2]}, version ${version(regular)}`,
    `from ${ATKINSON}, version ${version(ATKINSON)}`,
    `lit-html ${version("lit-html")}, by`,
    `Temml ${version("temml")}, by`,
  ];
  for (const words of named) {
    const after = notice.split(words)[1];
    assert.ok(after !== undefined && !/^\.?\d/.test(after), `NOTICE says: ${words}`);
  }
});

test("each library and font has its licence beside it", () => {
  const files = new Set(kept());
  assert.ok(files.has("vendor/lit-html/LICENSE"));
  assert.ok(files.has("vendor/temml/LICENSE"));
  assert.ok(files.has("fonts/LICENSE-Redaction.txt"));
  assert.ok(files.has("fonts/LICENSE-Atkinson-Hyperlegible-Next.txt"));
});

test("Temml's font file is not kept, nor asked for", () => {
  // Its name table says that it may not be used commercially (NOTICE).
  assert.ok(!kept().some((path) => path.endsWith(".woff2") && /temml/i.test(path)));
  const css = read(join(WEB, "formula/formula.css")).toString();
  assert.doesNotMatch(css, /@font-face|font-family:[^;]*Temml|url\("data/);
});

test("each package is pinned exactly, and installed as the lock holds it", () => {
  for (const [name, version] of Object.entries(PACKAGE.devDependencies)) {
    assert.match(version, /^\d+\.\d+\.\d+$/, name);
    assert.equal(LOCK.packages[`node_modules/${name}`].version, version, name);
    assert.equal(json(join(MODULES, name, "package.json")).version, version, name);
  }
});

/** Each `@font-face` of a style sheet: its file's name and its range. */
function faces(css) {
  return [...css.matchAll(/@font-face\s*{([^}]*)}/g)].map(([, body]) => ({
    file: body.match(/url\(["']?[^"')]*?([^/"')]+\.woff2)["']?\)/)[1],
    range: body.match(/unicode-range:\s*([^;]+);/)[1].replace(/\s+/g, ""),
  }));
}

test("each typeface is declared with the range its package gives it", () => {
  const declared = faces(read(join(WEB, "tokens.css")).toString());
  const fonts = kept().filter((path) => path.endsWith(".woff2"));
  assert.deepEqual(declared.map((face) => `fonts/${face.file}`).sort(), fonts.sort());
  for (const { file, range } of declared) {
    const [, name, subset, weight] = file.match(
      /^(.+?)-(latin|latin-ext)-(\d+)-normal\.woff2$/,
    );
    const css = join(MODULES, "@fontsource", name, `${weight}.css`);
    assert.ok(existsSync(css), css);
    const theirs = faces(read(css).toString()).find((face) => face.file === file);
    assert.equal(range, theirs.range, `${file} (${subset})`);
  }
});
