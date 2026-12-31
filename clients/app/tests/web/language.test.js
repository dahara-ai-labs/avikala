// The list of languages that a document's is chosen from (#388): its order, and
// what is found by what is typed.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  found,
  given,
  lineOf,
  ordered,
} from "../../src/avikala_app/web/language/model.js";

/** @returns {import("../../src/avikala_app/web/language/model.js").Entry} */
const entry = (code, name, own = [], also = [], codes = [code]) => ({
  code,
  codes,
  name,
  own,
  also,
});

const ALL = [
  entry("as", "Assamese", ["অসমীয়া"], [], ["as", "asm"]),
  entry("bn", "Bengali", ["বাংলা"], ["Bangla"], ["bn", "ben"]),
  entry("en", "English", [], [], ["en", "eng"]),
  entry("gu", "Gujarati", ["ગુજરાતી"], [], ["gu", "guj"]),
  entry("hi", "Hindi", ["हिन्दी", "हिंदी"], [], ["hi", "hin"]),
  entry("or", "Odia", ["ଓଡ଼ିଆ"], ["Oriya"], ["or", "ori", "ory"]),
  entry("sat", "Santali", ["ᱥᱟᱱᱛᱟᱲᱤ"]),
  entry("ur", "Urdu", ["اردو"], [], ["ur", "urd"]),
];

const codes = (list) => list.map((one) => one.code);

test("English, Hindi and Bengali stand first, and the rest by their names", () => {
  assert.deepEqual(codes(ordered(ALL)), [
    "en",
    "hi",
    "bn",
    "as",
    "gu",
    "or",
    "sat",
    "ur",
  ]);
});

test("the one chosen last stands before them", () => {
  assert.deepEqual(codes(ordered(ALL, "ur")).slice(0, 4), ["ur", "en", "hi", "bn"]);
  assert.deepEqual(codes(ordered(ALL, "hi")).slice(0, 3), ["hi", "en", "bn"]);
});

test("what is offered for a document stands before all", () => {
  assert.deepEqual(codes(ordered(ALL, "ur", ["bn", "as"])).slice(0, 4), [
    "bn",
    "as",
    "ur",
    "en",
  ]);
});

for (const typed of ["ব", "ben", "bangla", "BENG", " bn ", "বাং"]) {
  test(`Bengali is found by ${JSON.stringify(typed)}`, () => {
    assert.equal(found(ordered(ALL), typed)[0].code, "bn");
  });
}

test("what begins with what is typed stands before what holds it", () => {
  // "an" is in Bangla and in Santali, and nothing begins with it.
  assert.equal(found(ordered(ALL), "san")[0].code, "sat");
  assert.equal(found(ordered(ALL), "as")[0].code, "as");
  assert.equal(found(ordered(ALL), "or")[0].code, "or");
});

test("a letter written as two code points is found as one, and a joiner passed over", () => {
  assert.equal(found(ALL, "ଓଡ\u0b3cିଆ")[0].code, "or");
  assert.equal(found(ALL, "ଓ\u0b5c")[0].code, "or");
  assert.equal(found(ALL, "हिन\u200d्दी")[0].code, "hi");
});

test("what names none finds none, and nothing typed finds all", () => {
  assert.deepEqual(found(ALL, "klingon"), []);
  assert.equal(found(ALL, "  ").length, ALL.length);
});

test("what is said of a document given is its code, several or none", () => {
  assert.equal(given({ language: "bn" }), "bn");
  assert.equal(given({ several: true }), "several");
  assert.equal(given({}), "none");
  assert.equal(given(undefined), "none");
});

test("the line of a choice says its names and what is not read well", () => {
  const listed = [{ ...ALL[3], note: "Gujarati cannot be read well yet." }, ALL[2]];
  assert.deepEqual(lineOf({ language: "gu" }, listed), {
    code: "gu",
    name: "Gujarati",
    own: "ગુજરાતી",
    note: "Gujarati cannot be read well yet.",
  });
  assert.deepEqual(lineOf({ language: "en" }, listed), {
    code: "en",
    name: "English",
  });
  assert.deepEqual(lineOf({ several: true }, listed), { several: true });
  assert.deepEqual(lineOf({}, listed), {});
  assert.deepEqual(lineOf(undefined, listed), {});
});
