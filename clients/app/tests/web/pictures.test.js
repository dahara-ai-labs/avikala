// The page pictures the web page holds are few, however long the document is (C321):
// one that nothing shows is released, and no more than the limit are held or on
// their way at once.

import assert from "node:assert/strict";
import { test } from "node:test";
import { pictureStore } from "../../src/avikala_app/web/page/pictures.js";

/** A store whose pictures arrive when the test says. */
function store(options = {}) {
  const asked = [];
  const made = new Set();
  let count = 0;
  let most = 0;
  const found = pictureStore({
    limit: 3,
    atOnce: 2,
    ...options,
    load: (page, width, signal, small) =>
      new Promise((done, fail) => {
        asked.push({ page, width, signal, small, done, fail });
      }),
    make: () => {
      const url = `blob:${++count}`;
      made.add(url);
      most = Math.max(most, made.size);
      return url;
    },
    drop: (url) => assert.ok(made.delete(url), `released twice: ${url}`),
  });
  return {
    ...found,
    asked,
    made,
    most: () => most,
    /** Let the pictures asked for and not given up on arrive, and all that follow. */
    async arrive() {
      for (let at = 0; at < asked.length; at += 1) {
        const request = asked[at];
        if (!request.settled && !request.signal.aborted) request.done(new Blob());
        request.settled = true;
        await new Promise((next) => setImmediate(next));
      }
    },
  };
}

/** Something that shows a picture, and what it was last given. */
function holder() {
  const shown = { url: undefined, failed: undefined };
  return {
    shown,
    on: (url, failed) => Object.assign(shown, { url, failed }),
  };
}

test("what is loaded is told whether only a thumbnail waits for it", async () => {
  const pictures = store({ atOnce: 1 });
  const [other, thumb, page] = [holder(), holder(), holder()];
  pictures.show(other, { page: 2, width: 800 }, other.on);
  pictures.show(thumb, { page: 1, width: 200, thumb: true }, thumb.on);
  pictures.show(page, { page: 1, width: 800 }, page.on);
  await pictures.arrive();

  assert.deepEqual(
    pictures.asked.map(({ page, width, small }) => [page, width, small]),
    [
      [2, 800, false],
      [1, 800, false],
      [1, 200, true],
    ],
  );
});

test("a picture is loaded once, shown, and released with its last holder", async () => {
  const pictures = store();
  const [first, second] = [holder(), holder()];

  pictures.show(first, { page: 1, width: 800 }, first.on);
  pictures.show(second, { page: 1, width: 800 }, second.on);
  await pictures.arrive();

  assert.equal(pictures.asked.length, 1);
  assert.deepEqual([first.shown.url, second.shown.url], ["blob:1", "blob:1"]);
  pictures.release(first);
  assert.equal(pictures.made.size, 1);
  pictures.release(second);
  assert.equal(pictures.made.size, 0);
});

test("a wider picture of the same page serves for a narrower one", async () => {
  const pictures = store();
  const [paper, thumb] = [holder(), holder()];
  pictures.show(paper, { page: 4, width: 1200 }, paper.on);
  await pictures.arrive();

  pictures.show(thumb, { page: 4, width: 200, thumb: true }, thumb.on);

  assert.equal(thumb.shown.url, paper.shown.url);
  assert.equal(pictures.asked.length, 1);
});

test("a picture that nothing waits for any more is given up on", async () => {
  const pictures = store();
  const [first, second, third] = [holder(), holder(), holder()];
  pictures.show(first, { page: 1, width: 200 }, first.on);
  pictures.show(second, { page: 2, width: 200 }, second.on);
  pictures.show(third, { page: 3, width: 200 }, third.on);
  // Two are asked for at once, and the third waits.
  assert.equal(pictures.asked.length, 2);

  pictures.release(first);
  pictures.release(third);
  await pictures.arrive();

  assert.ok(pictures.asked[0].signal.aborted);
  assert.deepEqual(
    pictures.asked.map((request) => request.page),
    [1, 2],
  );
  assert.equal(first.shown.url, undefined);
  assert.equal(pictures.made.size, 1);
});

test("never more are held than the limit, and pages come before thumbnails", async () => {
  const pictures = store();
  const thumbs = [1, 2, 3].map((page) => {
    const one = holder();
    pictures.show(one, { page, width: 200, thumb: true }, one.on);
    return one;
  });
  await pictures.arrive();

  const paper = holder();
  pictures.show(paper, { page: 7, width: 1200 }, paper.on);
  await pictures.arrive();

  assert.ok(paper.shown.url);
  assert.equal(pictures.most(), 3);
  assert.equal(pictures.made.size, 3);
  assert.equal(thumbs.filter((one) => one.shown.url === null).length, 1);

  // With room again, the thumbnail that gave way is shown again.
  pictures.release(paper);
  await pictures.arrive();
  assert.equal(thumbs.filter((one) => one.shown.url).length, 3);
});

test("a picture of another width takes the place of the one shown once it is there", async () => {
  const pictures = store();
  const paper = holder();
  pictures.show(paper, { page: 1, width: 600 }, paper.on);
  await pictures.arrive();

  pictures.show(paper, { page: 1, width: 1200 }, paper.on);
  assert.equal(paper.shown.url, "blob:1");
  await pictures.arrive();

  assert.equal(paper.shown.url, "blob:2");
  assert.deepEqual([...pictures.made], ["blob:2"]);
});

test("why a picture cannot be had is said, and it can be asked for again", async () => {
  const pictures = store();
  const paper = holder();
  pictures.show(paper, { page: 1, width: 600 }, paper.on);

  pictures.asked[0].settled = true;
  pictures.asked[0].fail(Object.assign(new Error(), { reason: "gone" }));
  await new Promise((next) => setImmediate(next));
  assert.deepEqual(paper.shown, { url: null, failed: "gone" });

  pictures.release(paper);
  pictures.show(paper, { page: 1, width: 600 }, paper.on);
  assert.equal(pictures.asked.length, 2);
});

test("asked to show another page, it lets go of the one it showed at once", async () => {
  const pictures = store();
  const crop = holder();
  pictures.show(crop, { page: 1, width: 800 }, crop.on);
  await pictures.arrive();

  pictures.show(crop, { page: 3, width: 800 }, crop.on);

  // Never the old page's pixels in the new part's place.
  assert.equal(crop.shown.url, null);
  assert.equal(pictures.made.size, 0);
  await pictures.arrive();
  assert.equal(crop.shown.url, "blob:2");
});

test("a part cut from a page takes a wider picture of it, held or coming", async () => {
  const held = store();
  const [paper, figure, other] = [{}, {}, {}];
  held.show(paper, { page: 1, width: 1600 }, () => {});
  held.show(figure, { page: 1, width: 800, atLeast: true }, () => {});
  await held.arrive();
  // Wider than what is held: a picture of its own.
  held.show(other, { page: 1, width: 2000, atLeast: true }, () => {});
  await held.arrive();

  assert.deepEqual(
    held.asked.map((request) => request.width),
    [1600, 2000],
  );
});

test("what is on the screen is asked for before what was scrolled past", async () => {
  let front = 1;
  const pictures = store({
    atOnce: 1,
    limit: 12,
    rank: (page) => Math.abs(page - front),
  });
  const held = [1, 2, 3, 9].map((page) => [page, holder()]);
  for (const [page, one] of held) pictures.show(one, { page, width: 800 }, one.on);

  front = 9;
  await pictures.arrive();

  // The first was on its way already.
  assert.deepEqual(
    pictures.asked.map((one) => one.page),
    [1, 9, 3, 2],
  );
});

test("thumbnails take one place on the way, so that a page need not wait", () => {
  const pictures = store({ atOnce: 2, limit: 12 });
  for (const page of [1, 2, 3]) {
    const thumb = holder();
    pictures.show(thumb, { page, width: 200, thumb: true }, thumb.on);
  }
  assert.equal(pictures.asked.length, 1);

  const paper = holder();
  pictures.show(paper, { page: 7, width: 800 }, paper.on);

  assert.deepEqual(
    pictures.asked.map((one) => one.page),
    [1, 7],
  );
});

test("with no room, a page nearer the screen takes the place of a farther one", async () => {
  let front = 1;
  const pictures = store({ limit: 2, rank: (page) => Math.abs(page - front) });
  const held = new Map([1, 2, 3].map((page) => [page, holder()]));
  for (const [page, one] of held) pictures.show(one, { page, width: 800 }, one.on);
  await pictures.arrive();
  assert.equal(held.get(3).shown.url, undefined);

  front = 3;
  pictures.reorder();
  await pictures.arrive();

  assert.equal(held.get(1).shown.url, null);
  assert.ok(held.get(3).shown.url);
  assert.equal(pictures.made.size, 2);
  // And settles: nothing is taken back and forth.
  const asked = pictures.asked.length;
  pictures.reorder();
  await pictures.arrive();
  assert.equal(pictures.asked.length, asked);
});

test("for paper every picture is held, and the limit holds again after", async () => {
  const pictures = store();
  const held = Array.from({ length: 6 }, holder);
  pictures.keepAll(true);
  for (const [at, one] of held.entries())
    pictures.show(one, { page: at + 1, width: 800 }, one.on);
  await pictures.arrive();

  assert.equal(pictures.made.size, 6);
  pictures.keepAll(false);
  for (const one of held) pictures.release(one);
  assert.equal(pictures.made.size, 0);
  const after = Array.from({ length: 6 }, holder);
  for (const [at, one] of after.entries())
    pictures.show(one, { page: at + 1, width: 800 }, one.on);
  await pictures.arrive();
  assert.equal(pictures.made.size, 3);
});
