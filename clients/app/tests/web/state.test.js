// What the shell says for each thing it can know, and when it asks again.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  askAgainIn,
  headline,
  listedWords,
  missedHead,
  refusal,
  screen,
  sinceChanged,
  verdict,
} from "../../src/avikala_app/web/state.js";

function engine(state, more = {}) {
  return {
    kind: "state",
    state: {
      engine: { state, host: "127.0.0.1:18080", on_this_computer: true, ...more },
      limits: { document_bytes: 104_857_600, pages: 500, result_bytes: 67_108_864 },
    },
  };
}

const ELSEWHERE = { host: "gpu.example:443", on_this_computer: false };

/** Every word of a screen. */
function words(known) {
  const { status, remote, cover } = screen(known);
  const title = cover?.title.map((line) => line.join("")).join(" ");
  return [status?.words, remote, title, cover?.lead, cover?.note]
    .filter(Boolean)
    .join(" ");
}

test("with an engine here, nothing leaves the computer", () => {
  const { status, remote, cover } = screen(engine("ready"));

  assert.deepEqual(status, {
    sign: "here",
    words: "Everything is read on this computer, and nothing leaves it.",
  });
  assert.equal(remote, null);
  // No engine has to be started: what is left is to give it a document.
  assert.equal(cover.choose, true);
  assert.equal(cover.command, undefined);
  assert.equal(cover.note, "PDF, PNG or JPEG, up to 100 MB and 500 pages.");
});

for (const state of ["ready", "not_answering"]) {
  test(`an engine elsewhere that is ${state} is always named`, () => {
    const found = screen(engine(state, ELSEWHERE));

    assert.equal(
      found.remote,
      "Pictures of the regions of a document go to gpu.example:443.",
    );
    assert.doesNotMatch(words(engine(state, ELSEWHERE)), /nothing leaves/);
  });
}

test("an engine that is loading its model is said to be starting", () => {
  const known = engine("starting");

  const { status, cover } = screen(known);

  assert.deepEqual(status, { sign: "none", words: "The engine is starting." });
  assert.equal(headline(cover.title), "The engine is starting.");
  assert.match(cover.lead, /goes on by itself/);
  assert.equal(cover.command, undefined);
  // It is asked again until it is ready.
  assert.equal(askAgainIn(known), 2000);
});

test("with no engine it shows the command that sets one up", () => {
  const known = engine("none", {
    command: "uv run avikala setup",
    command_download_bytes: 2_288_081_786,
  });
  const { status, cover } = screen(known);

  assert.equal(status.words, "No engine is running.");
  assert.equal(cover.command, "uv run avikala setup");
  assert.match(cover.note, /2\.3 GB/);
  assert.match(cover.lead, /this page will notice/);
});

test("with an engine set up here a document can be given, and the app starts it", () => {
  const known = engine("none", { starts_itself: true });
  const { status, cover } = screen(known);

  assert.match(status.words, /The engine starts with your first document\./);
  assert.equal(cover.choose, true);
  assert.equal(cover.command, undefined);
  assert.equal(askAgainIn(known), null);
});

test("what the command downloads is the size the app was told", () => {
  const of = (bytes) =>
    screen(
      engine("none", {
        command: "uv run avikala setup --profile another",
        command_download_bytes: bytes,
      }),
    ).cover.note;

  assert.match(of(9_117_963_138), /downloads about 9\.1 GB\./);
  assert.match(of(640_000_000), /downloads about 640 MB\./);
});

test("where no command starts one, it says how to name an engine", () => {
  const { cover } = screen(engine("none"));

  assert.equal(cover.command, undefined);
  assert.equal(cover.note, undefined);
  assert.match(cover.lead, /--engine-url/);
});

test("what else listens there is named as that, with what to run", () => {
  const screenShown = screen(engine("other", { command: "avikala setup" }));
  const without = screen(engine("other"));

  assert.equal(screenShown.status?.words, "No engine is running.");
  assert.match(screenShown.cover?.lead ?? "", /^Something else listens at /);
  assert.match(screenShown.cover?.lead ?? "", /nothing is sent to it/);
  assert.equal(screenShown.cover?.command, "avikala setup");
  assert.match(without.cover?.lead ?? "", /^Something else listens at /);
  assert.match(without.cover?.lead ?? "", /--engine-url/);
  assert.equal(without.cover?.command, undefined);
  assert.equal(askAgainIn(engine("other")), 2000);
});

test("an engine that does not answer is said, with where it was looked for", () => {
  const { status, cover } = screen(engine("not_answering"));

  assert.equal(status.words, "The engine does not answer.");
  assert.match(cover.lead, /127\.0\.0\.1:18080/);
});

test("a page with no key says where to get one", () => {
  const { status, cover } = screen({ kind: "no_key" });

  assert.equal(status, null);
  assert.match(cover.lead, /terminal/);
});

test("a server that is gone is said", () => {
  assert.match(screen({ kind: "gone" }).cover.lead, /avikala app/);
});

test("nothing is said before anything is known", () => {
  assert.deepEqual(screen({ kind: "asking" }), {
    status: null,
    remote: null,
    cover: null,
  });
});

test("nothing is ever said to be correct", () => {
  const all = [
    engine("ready"),
    engine("none"),
    engine("not_answering"),
    engine("ready", ELSEWHERE),
    { kind: "no_key" },
    { kind: "gone" },
  ];

  for (const known of all) assert.doesNotMatch(words(known), /\bcorrect\b/i);
});

test("it asks again only while an engine here is not ready", () => {
  assert.equal(askAgainIn(engine("none")), 2000);
  assert.equal(askAgainIn(engine("not_answering")), 2000);
  assert.equal(askAgainIn(engine("ready")), null);
  // Asking an engine elsewhere can start a machine that costs money.
  assert.equal(askAgainIn(engine("not_answering", ELSEWHERE)), null);
  for (const kind of ["asking", "no_key", "gone"]) {
    assert.equal(askAgainIn({ kind }), null);
  }
});

test("each headline reads as words, however it is broken into lines", () => {
  const headlines = [
    engine("ready"),
    engine("none"),
    engine("not_answering"),
    { kind: "no_key" },
    { kind: "gone" },
  ].map((known) => headline(screen(known).cover.title));

  assert.deepEqual(headlines, [
    "Drop a document here.",
    "No engine yet.",
    "No answer.",
    "No key here.",
    "Stopped.",
  ]);
});

const NONE = { failed: 0, doubtful: 0, does_not_add_up: 0, could_not_be_judged: 0 };
const READ = { id: "reading", name: "Every part found was read", state: "done" };
const NOT_RUN = {
  id: "tables",
  name: "Shape and stated totals of tables",
  state: "could_not_run",
  why: "The page was read whole.",
};

function read(findings = {}, checks = [READ]) {
  return { state: "finished", findings: { ...NONE, ...findings }, checks };
}

test("with nothing found it says so, and what was checked", () => {
  const { head, text, first } = verdict(read());

  assert.equal(head, "No problem found");
  assert.equal(
    text,
    "What was checked: every part found was read. A mistake that these checks cannot see is still possible.",
  );
  assert.equal(first, false);
});

test("where a check could not run, that is said first", () => {
  const { head, text } = verdict(read({}, [READ, NOT_RUN]));

  assert.equal(head, "Not everything was checked");
  assert.equal(
    text,
    "Not checked: shape and stated totals of tables. The page was read whole. What was checked: every part found was read.",
  );
});

test("places to look at are counted in words, and told by kind", () => {
  const one = verdict(read({ doubtful: 1 }));
  assert.equal(one.head, "One place needs a look");
  assert.equal(one.text, "1 doubtful.");
  assert.equal(one.first, true);

  const four = verdict(read({ failed: 1, doubtful: 1, does_not_add_up: 2 }));
  assert.equal(four.head, "Four places need a look");
  assert.equal(four.text, "1 not read, 2 that do not add up, 1 doubtful.");
});

test("where all that was found was not read, that is what is said", () => {
  const two = verdict(read({ failed: 2, could_not_be_judged: 1 }));
  assert.equal(two.head, "Two places were not read");
  assert.equal(two.text, "1 place could not be judged.");
  assert.equal(two.first, true);
});

test("with places to look at, a check that could not run is still said first", () => {
  const found = verdict(read({ doubtful: 2 }, [READ, NOT_RUN]));

  assert.equal(found.head, "Two places need a look");
  assert.equal(
    found.text,
    "Not everything was checked: shape and stated totals of tables. The page was read whole. 2 doubtful.",
  );
});

test("what could not be judged is said, and is not counted as a place to look at", () => {
  const found = verdict(read({ could_not_be_judged: 2 }));
  assert.equal(found.head, "Two places could not be judged");
  assert.equal(
    found.text,
    "Nothing is claimed about them. What was checked: every part found was read.",
  );
  assert.equal(found.first, false);

  const marked = verdict(read({ doubtful: 1, could_not_be_judged: 1 }));
  assert.equal(marked.text, "1 doubtful. 1 place could not be judged.");
});

test("a document of the list says where it stands", () => {
  const listed = (more) => ({
    state: "finished",
    findings: NONE,
    checks: [READ],
    ...more,
  });

  assert.equal(listedWords(listed()), "No problem found");
  assert.equal(
    listedWords(listed({ checks: [READ, NOT_RUN] })),
    "Not everything was checked",
  );
  assert.equal(
    listedWords(listed({ findings: { ...NONE, doubtful: 1 } })),
    "1 place needs a look",
  );
  assert.equal(
    listedWords(listed({ findings: { ...NONE, failed: 2 } })),
    "2 places were not read",
  );
  assert.equal(listedWords(listed({ state: "failed" })), "Not opened");
  assert.equal(listedWords(listed({ state: "opening" })), "Opening");
});

test("a document that is refused is named, with why", () => {
  const codes = {
    document_too_large: "a.pdf is too large",
    unsupported_document_type: "a.pdf is not a PDF or a picture",
    unreadable_document: "a.pdf cannot be opened",
    too_many_pages: "a.pdf has too many pages",
    processing_failed: "a.pdf could not be opened",
    result_too_large: "The result of a.pdf is too large",
    result_invalid: "a.pdf has no result",
    result_mismatch: "The result is not of a.pdf",
  };

  for (const [code, title] of Object.entries(codes)) {
    assert.deepEqual(refusal("a.pdf", { code, message: "Why." }), {
      title,
      lead: "Why.",
    });
  }
});

test("no verdict, list or refusal says that anything is correct", () => {
  const all = [
    verdict(read()),
    verdict(read({}, [READ, NOT_RUN])),
    verdict(read({ failed: 2, doubtful: 1 })),
  ];

  for (const words of all)
    assert.doesNotMatch(Object.values(words).join(" "), /\bcorrect\b/i);
});

test("a server that is gone is to be started as the page was told", () => {
  const { cover } = screen({ kind: "gone" }, "uv run avikala app");

  assert.match(cover.lead, /Run uv run avikala app again/);
});

// What was not looked at, or could not be judged, is said wherever what was found
// is: each case is what was found, whether a check did not run, how many places
// could not be judged, and, where the document was not read to its end, how far it
// came.
const CASES = [
  // found, missed, unjudged, the headline, the list of documents, the state
  [{}, false, 0, "No problem found", "No problem found"],
  [{}, true, 0, "Not everything was checked", "Not everything was checked"],
  [{}, false, 1, "One place could not be judged", "1 place could not be judged"],
  [{}, false, 3, "Three places could not be judged", "3 places could not be judged"],
  [
    {},
    true,
    2,
    "Not everything was checked",
    "Not everything was checked. 2 places could not be judged",
  ],
  [{ doubtful: 1 }, false, 0, "One place needs a look", "1 place needs a look"],
  [
    { doubtful: 1 },
    true,
    0,
    "One place needs a look",
    "1 place needs a look. Not everything was checked",
  ],
  [
    { doubtful: 2 },
    false,
    1,
    "Two places need a look",
    "2 places need a look. 1 place could not be judged",
  ],
  [
    { failed: 2 },
    true,
    1,
    "Two places were not read",
    "2 places were not read. Not everything was checked. 1 place could not be judged",
  ],
  [{}, false, 0, "Not read yet", "Waiting for its turn", "waiting"],
  [{}, false, 0, "Not read yet", "Opening", "opening"],
  [{}, false, 0, "Still reading", "Reading", "reading"],
  [{}, false, 0, "Reading was stopped", "Reading was stopped", "stopped"],
  [{}, false, 0, "Not read to its end", "Not opened", "failed"],
  [
    { doubtful: 1 },
    false,
    0,
    "One place needs a look",
    "Reading. 1 place needs a look",
    "reading",
  ],
  [
    {},
    true,
    0,
    "Not everything was checked",
    "Reading was stopped. Not everything was checked",
    "stopped",
  ],
  [
    {},
    false,
    1,
    "One place could not be judged",
    "Reading. 1 place could not be judged",
    "reading",
  ],
];

for (const [found, missed, unjudged, head, listed, state = "finished"] of CASES) {
  const said = `${JSON.stringify(found)}, missed ${missed}, unjudged ${unjudged}, ${state}`;
  test(`what is said of ${said}`, () => {
    const findings = { ...NONE, ...found, could_not_be_judged: unjudged };
    const checks = missed ? [READ, NOT_RUN] : [READ];
    const whole = verdict({ state, findings, checks });
    const short = listedWords({ state, findings, checks });

    assert.equal(whole.head, head);
    assert.equal(short, listed);
    const all = `${whole.head}. ${whole.text}`;
    assert.equal(/not everything was checked/i.test(all), missed, all);
    if (missed) assert.match(all, /shape and stated totals of tables/);
    assert.equal(/could not be judged/.test(all), unjudged > 0, all);
    // A document that was not read to its end is said to be so.
    const ended = state === "finished";
    assert.equal(/read to its end/.test(all), !ended, all);
    // It stands alone only where nothing is left open.
    const clear = ended && !Object.keys(found).length && !missed && !unjudged;
    assert.equal(all.includes("No problem found"), clear, all);
    assert.equal(short === "No problem found", clear);
  });
}

test("after a change no check stands for what was changed", () => {
  const checks = sinceChanged([READ, NOT_RUN]);

  assert.deepEqual(checks.slice(0, 2), [READ, NOT_RUN]);
  assert.deepEqual(checks.slice(2), [
    {
      id: "changed",
      name: "What you changed",
      state: "could_not_run",
      why: "The check that every part found was read did not run again on what you changed.",
    },
  ]);
  // Where none ran, that is said too.
  assert.equal(
    sinceChanged([])[0].why,
    "What you changed was not checked. No check has run on it.",
  );
});

test("what did not run again after a change is named in plain words", () => {
  const done = (id, name) => ({ id, name, state: "done" });
  const checks = [
    READ,
    done("tables", NOT_RUN.name),
    done("lost_column", "Whether a table may have lost a column"),
    done("language_script", "Whether the text is in the script of the named language"),
    done("statement", "Balances of a statement"),
  ];
  const why = (again, partly) => sinceChanged(checks, again, partly).at(-1).why;
  const others =
    "the check for a lost column, the check of the text’s script and " +
    "the check “Balances of a statement”";

  // Every change was checked again by the check of tables.
  assert.equal(
    why(true),
    `${others[0].toUpperCase()}${others.slice(1)} did not run again on what you changed.`,
  );
  assert.equal(
    why(false),
    "The check that every part found was read, the check of tables’ shape and totals, " +
      `${others} did not run again on what you changed.`,
  );
  // A table was checked again, and something else was changed too.
  assert.equal(
    why(false, true),
    `The check that every part found was read, ${others} did not run again on what ` +
      "you changed. The check of tables’ shape and totals did not run on all of " +
      "what you changed.",
  );
  // Nothing is left to say where all that ran has run again.
  assert.deepEqual(sinceChanged(checks.slice(0, 2), true), checks.slice(0, 2));
});

test("nothing is said to be without a problem, or dealt with, after a change", () => {
  const states = ["waiting", "opening", "reading", "finished", "stopped", "failed"];
  for (const state of states) {
    for (const checks of [[], [READ], [READ, NOT_RUN]]) {
      for (const doubtful of [0, 2]) {
        for (const unjudged of [0, 1]) {
          for (const [changed, left] of [
            [0, 0],
            [1, 0],
            [0, 1],
            [2, 3],
          ]) {
            const findings = { ...NONE, doubtful, could_not_be_judged: unjudged };
            const said = verdict({
              state,
              findings,
              checks: changed ? sinceChanged(checks) : checks,
              dealt: { changed: 0, left },
            });
            const short = listedWords({
              state,
              findings,
              checks,
              corrected: { changed, left },
            });
            const all = `${said.head}. ${said.text}`;
            const what = JSON.stringify([
              state,
              checks.length,
              doubtful,
              changed,
              left,
            ]);
            if (!changed) continue;
            assert.doesNotMatch(all, /No problem found/, what);
            assert.doesNotMatch(said.head, /dealt with/, what);
            assert.match(all, /what you changed/i, what);
            assert.doesNotMatch(short, /No problem found|look/, what);
            if (!["failed", "opening", "waiting"].includes(state))
              assert.match(short, /Changed by you/, what);
          }
        }
      }
    }
  }
});

test("where a check did not run, not every mark is said to be dealt with", () => {
  for (const state of ["could_not_run", "incomplete"]) {
    const said = verdict({
      state: "finished",
      findings: NONE,
      checks: [READ, { ...NOT_RUN, state }],
      dealt: { changed: 0, left: 1 },
    });

    assert.equal(said.head, "Not everything was checked");
    assert.doesNotMatch(said.text, /Every mark is dealt with/);
    // What was answered is still counted, after what was not checked.
    assert.match(said.text, /^(Not checked|Not every table).* 1 left as read\./);
  }
});

test("the list says what was marked, not what needs a look, once any is answered", () => {
  const listed = {
    state: "finished",
    findings: { ...NONE, doubtful: 4 },
    checks: [READ],
    corrected: { changed: 0, left: 4 },
  };

  assert.equal(listedWords(listed), "4 places marked. 4 left as read");
});

test("of a document that a person changed, no problem found is never said", () => {
  const said = verdict({
    state: "finished",
    findings: NONE,
    checks: [READ],
    dealt: { changed: 0, left: 0, edited: true },
  });

  assert.equal(said.head, "Checked again");
  assert.match(said.text, /With your changes, these checks found nothing\./);
  assert.doesNotMatch(`${said.head} ${said.text}`, /No problem found/);
});

const PART = {
  id: "lost_column",
  name: "Whether a table may have lost a column",
  state: "incomplete",
  why: "Nothing was read of page 2.",
};
const TOTALS = { ...PART, id: "tables", name: NOT_RUN.name, why: "One was not." };
const OTHER = { ...PART, id: "other", name: "Other", why: "Some of it." };

test("a check that ran on only some of it says so, of what", () => {
  const said = (check) => verdict(read({}, [READ, check]));
  const looked = "What was checked: every part found was read.";

  assert.deepEqual(said(PART), {
    head: "Not everything was checked",
    text: `Not every table could be checked for a lost column. ${PART.why} ${looked}`,
    first: false,
  });
  assert.equal(
    said(TOTALS).text,
    `Not every table could be checked. ${TOTALS.why} ${looked}`,
  );
  assert.equal(said(OTHER).text, `Checked only in part: other. ${OTHER.why} ${looked}`);
  assert.equal(
    verdict(read({ doubtful: 1 }, [READ, NOT_RUN, PART])).text,
    "Not everything was checked: shape and stated totals of tables. The page was " +
      `read whole. Not every table could be checked for a lost column. ${PART.why} ` +
      "1 doubtful.",
  );
  assert.equal(
    verdict(read({ doubtful: 1 }, [READ, PART])).text,
    `Not every table could be checked for a lost column. ${PART.why} 1 doubtful.`,
  );
});

test("no state but done ever ends in no problem found", () => {
  const states = ["done", "incomplete", "could_not_run"];
  for (const one of states) {
    for (const two of states) {
      for (const doubtful of [0, 1]) {
        const why = (state) => (state === "done" ? undefined : "Why.");
        const checks = [
          { ...READ, state: one, why: why(one) },
          { ...PART, state: two, why: why(two) },
        ];
        const whole = one === "done" && two === "done" && !doubtful;
        const said = verdict(read({ doubtful }, checks));
        const short = listedWords(read({ doubtful }, checks));
        const what = `${one} ${two} ${doubtful}`;
        assert.equal(said.head === "No problem found", whole, what);
        assert.equal(short === "No problem found", whole, what);
        if (one !== "done" || two !== "done") {
          assert.match(short, /Not everything was checked/, what);
          assert.match(
            `${said.head} ${said.text}`,
            /Not every|only in part|Not checked/,
          );
        }
        // What was checked only in part is not listed as checked.
        if (two !== "done" && !doubtful)
          assert.doesNotMatch(said.text, /What was checked: .*lost a column/, what);
      }
    }
  }
});

test("after a change a check that ran in part is among those not run again", () => {
  const added = sinceChanged([PART, NOT_RUN]).at(-1);

  assert.equal(
    added.why,
    "The check for a lost column did not run again on what you changed.",
  );
});

const places = (...rules) =>
  rules.map((rule, at) => ({ page: 1, element: `t${at}`, rule, reason: "R." }));
const gathered = (unjudged, more = {}) => ({
  id: "lost_column",
  name: "Whether a table may have lost a column",
  state: "done",
  unjudged,
  ...more,
});
const SMALL = gathered(places(...Array(12).fill("small_table")));
const TWELVE = "12 small tables were not checked for a lost column.";
const CAVEAT = "A mistake that these checks cannot see is still possible.";

test("places said under their check keep no problem to what was checked", () => {
  const document = read({ gathered: 12 }, [READ, SMALL]);

  assert.deepEqual(verdict(document), {
    head: "No problem found in what was checked",
    text:
      "What was checked: every part found was read; whether a table may have lost " +
      `a column. ${TWELVE} ${CAVEAT}`,
    first: false,
  });
  assert.equal(listedWords(document), "No problem found in what was checked");
  assert.equal(
    verdict(read({ gathered: 1 }, [gathered(places("small_table"))])).text,
    "What was checked: whether a table may have lost a column. " +
      `1 small table was not checked for a lost column. ${CAVEAT}`,
  );
  // Not all of them small: they are called tables.
  const mixed = gathered(places("small_table", "sideways"));
  assert.match(
    verdict(read({ gathered: 2 }, [mixed])).text,
    /\. 2 tables were not checked for a lost column\. /,
  );
});

test("they stand beside a mark, and are no place that needs a look", () => {
  const said = verdict(read({ doubtful: 1, gathered: 12 }, [READ, SMALL]));

  assert.equal(said.head, "One place needs a look");
  assert.equal(said.text, `1 doubtful. ${TWELVE}`);
  assert.equal(
    listedWords(read({ doubtful: 1, gathered: 12 }, [READ, SMALL])),
    "1 place needs a look",
  );
});

test("they are said however else the checks and the reading stand", () => {
  const short = gathered(SMALL.unjudged, { state: "incomplete", why: "Page 2." });
  const states = ["finished", "reading", "stopped", "failed"];
  for (const state of states) {
    for (const checks of [[SMALL], [short, NOT_RUN], sinceChanged([SMALL])]) {
      for (const could_not_be_judged of [0, 1]) {
        const findings = { ...NONE, could_not_be_judged, gathered: 12 };
        const said = verdict({ state, findings, checks });

        assert.match(said.text, /12 small tables were not checked/);
        assert.notEqual(said.head, "No problem found");
      }
    }
  }
});

test("the line counts tables, however many rules name one", () => {
  const twice = gathered([
    { page: 1, element: "t1", rule: "small_table", reason: "R." },
    { page: 1, element: "t1", rule: "further_table", reason: "R." },
    { page: 2, element: "t1", rule: "small_table", reason: "R." },
  ]);

  assert.match(
    verdict(read({ gathered: 3 }, [twice])).text,
    /\. 2 tables were not checked for a lost column\. /,
  );
});

test("a part that holds several tables is not called one table", () => {
  const said = (unjudged) =>
    verdict(read({ gathered: unjudged.length }, [gathered(unjudged)])).text;
  const several = { page: 1, element: "a", rule: "further_table", several: true };
  const small = { page: 1, element: "b", rule: "small_table" };

  assert.match(said([several]), /\. Tables in 1 part were not checked for a lost/);
  assert.match(said([several, small]), /\. Tables in 2 parts were not checked for a/);
  assert.match(said([small]), /\. 1 small table was not checked for a lost column\./);
});

test("what was not checked reads as not checked, in sentences that each begin", () => {
  const reading = {
    id: "reading",
    name: "Every part found was read",
    state: "could_not_run",
    why: "The reading did not finish.",
  };
  const changed = {
    id: "changed",
    name: "What you changed",
    state: "could_not_run",
    why: "The check for a lost column did not run again on what you changed.",
  };
  const said = verdict(read({ doubtful: 1 }, [reading, NOT_RUN, changed])).text;

  assert.equal(
    said,
    "Not everything was checked: whether every part found was read. The reading " +
      "did not finish. Shape and stated totals of tables. The page was read whole. " +
      "The check for a lost column did not run again on what you changed. 1 doubtful.",
  );
  // Said as it is, with no name of a check before it that would claim more.
  assert.equal(missedHead(changed), "");
  assert.equal(missedHead(reading), "Not checked: whether every part found was read.");
});

const NO_TOTAL =
  "No stated total was recognised in its tables, so no sums were checked.";
const SHAPE = { id: "tables", name: "Shape of tables", state: "done" };
const SUMS = {
  id: "totals",
  name: "Sums of stated totals",
  state: "could_not_run",
  why: NO_TOTAL,
};

test("where no total was recognised, not everything is said to be checked", () => {
  const said = verdict(read({}, [READ, SHAPE, SUMS]));

  assert.equal(said.head, "Not everything was checked");
  assert.match(said.text, /^No stated total was recognised in its tables/);
  assert.doesNotMatch(said.text, /Not checked: |stated totals/);
  assert.equal(missedHead(SUMS), "");
  const marked = verdict(read({ doubtful: 1 }, [READ, SHAPE, SUMS])).text;
  assert.match(marked, /^No stated total was recognised/);
  assert.doesNotMatch(marked, /sums of stated totals/);
});

test("after a change the counts of the totals that were read are not said", () => {
  const counted = {
    ...SHAPE,
    name: "Shape of tables and their stated totals (1 is marked)",
  };
  for (const again of [true, false]) {
    const [, tables] = sinceChanged([READ, counted], again);
    assert.equal(tables.name, "Shape and stated totals of tables");
  }
  // A change may have made a total recognisable: what was said of the reading is
  // said as that, and claims nothing of what stands now.
  for (const again of [true, false]) {
    const [, , totals] = sinceChanged([READ, SHAPE, SUMS], again);
    assert.equal(
      totals.why,
      "No stated total was recognised in its tables as they were read.",
    );
  }
  // A table of which no total is recognised was looked at for its shape alone.
  assert.equal(
    sinceChanged([SHAPE, SUMS]).at(-1).why,
    "The check of tables’ shape did not run again on what you changed.",
  );
});

const SOME_UNSUMMED = {
  ...SUMS,
  state: "incomplete",
  why: "In 1 of its tables with figures no stated total was recognised, so its sums were not checked.",
};

test("a table left unsummed is said once, and not as of every table", () => {
  const said = verdict(read({}, [READ, SHAPE, SOME_UNSUMMED]));

  assert.equal(said.head, "Not everything was checked");
  assert.equal(said.text.split(SOME_UNSUMMED.why).length, 2);
  for (const again of [true, false]) {
    const [, , totals] = sinceChanged([READ, SHAPE, SOME_UNSUMMED], again);
    assert.equal(
      totals.why,
      "In some of its tables no stated total was recognised as they were read.",
    );
  }
});

test("the sums of stated totals are never a check that did not run again", () => {
  const counted = {
    ...SHAPE,
    name: "Shape of tables and their stated totals (1 is marked)",
  };
  for (const [again, partly] of [
    [true, false],
    [false, true],
    [false, false],
  ]) {
    const said = sinceChanged([READ, counted, SOME_UNSUMMED], again, partly);
    const changed = said.find((check) => check.id === "changed")?.why ?? "";
    assert.doesNotMatch(changed, /Sums of stated totals/);
  }
});

// Where no check reads the words and they are not in letters a person here would
// know to check, or another language than English is named (#388).
const CAUTION = {
  head: "Nothing was marked",
  text: "No check reads the words: compare them with the page.",
};
const CLEAN = /No problem found/;

test("over such a document it is not said that no problem was found", () => {
  const found = verdict({ ...read(), caution: CAUTION });
  assert.equal(found.head, "Nothing was marked");
  assert.equal(
    found.text,
    "No check reads the words: compare them with the page. What was checked: every part found was read.",
  );
  assert.equal(found.first, false);
  assert.equal(listedWords({ ...read(), caution: CAUTION }), "Nothing was marked");
});

test("nor with places that a check could not judge and did not mark", () => {
  const gathered = {
    ...read({ gathered: 1 }, [
      READ,
      {
        id: "lost_column",
        name: "Whether a table may have lost a column",
        state: "done",
        unjudged: [{ page: 1, element: "p1-1", rule: "small_table", reason: "Small." }],
      },
    ]),
    caution: CAUTION,
  };
  const { head, text } = verdict(gathered);
  assert.equal(head, "Nothing was marked");
  assert.doesNotMatch(`${head} ${text} ${listedWords(gathered)}`, CLEAN);
});

test("changed or answered, it is still said that no check reads the words", () => {
  const changed = verdict({
    ...read(),
    dealt: { changed: 0, left: 0, edited: true },
    caution: CAUTION,
  });
  assert.equal(changed.head, "Checked again");
  assert.match(changed.text, /No check reads the words/);
  assert.doesNotMatch(changed.text, /mistake that these checks cannot see/);

  const answered = verdict({
    ...read(),
    dealt: { changed: 0, left: 2 },
    caution: CAUTION,
  });
  assert.equal(answered.head, "Every mark is dealt with");
  assert.match(answered.text, /No check reads the words/);
});

test("what needs a look is said as before", () => {
  const marked = { ...read({ doubtful: 1 }), caution: CAUTION };
  assert.deepEqual(verdict(marked), verdict(read({ doubtful: 1 })));
  assert.equal(listedWords(marked), "1 place needs a look");
});

const COUNTING = {
  head: "Checking the letters…",
  text: "",
  counting: /** @type {const} */ (true),
};
const NOT_YET = {
  id: "language_script",
  name: "Whether the text is in the script of the named language",
  state: /** @type {const} */ ("could_not_run"),
  why: "Checking the letters…",
};

test("while the letters are counted nothing is concluded, and no check has failed", () => {
  const given = { ...read({}, [READ, NOT_YET]), caution: COUNTING };
  assert.equal(verdict(given).head, "Checking the letters…");
  assert.doesNotMatch(verdict(given).text, /could not|did not run/i);
  assert.equal(listedWords(given), "Checking the letters…");
  assert.doesNotMatch(`${verdict(given).head} ${listedWords(given)}`, CLEAN);
});

test("once counted, a count that did not run is said as any check that did not", () => {
  const given = {
    ...read({}, [READ, { ...NOT_YET, why: "It could not be run." }]),
    caution: CAUTION,
  };
  assert.match(listedWords(given), /Not everything was checked/);
});

const SURE = {
  id: "unsure_reading",
  name: "Parts the reader was not sure of",
  state: /** @type {const} */ ("could_not_run"),
  why: "It was read before this was possible.",
  quiet: /** @type {const} */ (true),
};

test("a quiet check is no check that failed, and nothing claims it ran", () => {
  const given = read({}, [READ, SURE]);
  const { head, text } = verdict(given);
  assert.equal(head, "No problem found");
  assert.doesNotMatch(text, /not sure|read before/);
  assert.equal(listedWords(given), "No problem found");
  assert.doesNotMatch(text, /parts the reader/i);
});

test("where reading it again would help, that is said beside the headline", () => {
  const given = {
    ...read({}, [READ, { ...SURE, again: /** @type {const} */ (true) }]),
    caution: CAUTION,
  };
  const { head, text } = verdict(given);
  assert.equal(head, "Nothing was marked");
  assert.match(
    text,
    /Whether the reader was sure was not checked: read before this was possible\. Read it again to have it\./,
  );
});

const MUCH = "The reader was not sure of much of";

test("where much is unsure, that is the headline, and the count is under it", () => {
  const unsure = [{ id: "a", page: 1 }];
  const given = { ...read({ doubtful: 2 }), pages: [{}], unsure };
  const { head, text, first } = verdict(given);
  assert.equal(head, `${MUCH} this page`);
  assert.match(text, /^Compare it with the page\. 2 doubtful\./);
  assert.equal(first, true);
  assert.equal(listedWords(given), `${MUCH} this page. 2 places need a look`);
  // With every mark answered it stands no longer.
  const answered = verdict({ ...read(), unsure: [], dealt: { changed: 0, left: 2 } });
  assert.equal(answered.head, "Every mark is dealt with");
});

test("a check that was never asked changes no headline", () => {
  const quiet = {
    id: "unsure_reading",
    name: "Parts the reader was not sure of",
    state: "could_not_run",
    quiet: true,
  };
  const without = verdict(read());
  const given = verdict(read({}, [READ, quiet]));
  assert.equal(given.head, without.head);
  assert.equal(given.head, "No problem found");
});

test("it names the pages that are left, or the document", () => {
  const pages = [{}, {}, {}];
  const of = (unsure) => verdict({ ...read({ doubtful: 1 }), pages, unsure }).head;
  assert.equal(of([{ id: "a", page: 1 }]), `${MUCH} page 1`);
  assert.equal(
    of([
      { id: "a", page: 2 },
      { id: "b", page: 2 },
    ]),
    `${MUCH} page 2`,
  );
  assert.equal(
    of([
      { id: "a", page: 1 },
      { id: "b", page: 3 },
    ]),
    `${MUCH} 2 pages`,
  );
  assert.equal(of([{ id: "a" }, { id: "b", page: 3 }]), `${MUCH} this document`);
  assert.equal(of([]), "One place needs a look");
});

test("while letters are counted and other marks stand, that is said too", () => {
  const given = { ...read({ doubtful: 1 }, [READ, NOT_YET]), caution: COUNTING };
  const { head, text } = verdict(given);
  assert.equal(head, "One place needs a look");
  assert.match(text, /The letters are still being checked\./);
  assert.doesNotMatch(text, /Not everything was checked/);
});
