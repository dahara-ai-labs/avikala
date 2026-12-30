// The check on corrected figures (14.9) is asked for once of what is saved.

import assert from "node:assert/strict";
import { test } from "node:test";
import { rechecks } from "../../src/avikala_app/web/corrections/checked.js";

test("what another window saved meanwhile is not asked about without end", async () => {
  let asked = 0;
  const stamp = { result: "r", revision: 2 };
  const entries = [{ place: { element: "t", block: 1, row: 2, column: 2 } }];
  const again = rechecks({
    send: async () => {
      asked += 1;
      const body = { revision: 3, tables: [], findings: [] };
      return { status: 200, json: async () => body };
    },
    key: () => "k",
    id: "d",
    // As the controller does on being told: ask, if it has not been answered.
    changed: () => asked < 50 && again.follow(stamp, entries),
  });
  again.follow(stamp, entries);
  for (let turn = 0; turn < 20; turn += 1)
    await new Promise((done) => setImmediate(done));

  assert.equal(asked, 1);
  assert.equal(again.of(stamp, entries), undefined);
});
