// Tables made by chance from a seed, for the tests that hold a rule over many of
// them: cells that span rows and columns, headings or none, heading cells that
// reach into the body, and places that nothing was read for.

/** A number from 0 to 1 at each call, the same series for the same seed. */
export function chance(seed) {
  let state = seed >>> 0 || 1;
  return () => {
    state ^= state << 13;
    state ^= state >>> 17;
    state ^= state << 5;
    return (state >>> 0) / 2 ** 32;
  };
}

/** @param {() => number} next @param {number} from @param {number} to */
export const between = (next, from, to) => from + Math.floor(next() * (to - from + 1));

/**
 * A table as the server gives one: no two of its cells cover one place.
 *
 * @param {() => number} next
 */
export function madeTable(next) {
  const rows = between(next, 2, 14);
  const columns = between(next, 1, 5);
  const headings = between(next, 0, Math.min(2, rows - 1));
  const taken = new Set();
  /** @type {import("../../src/avikala_app/web/types.js").Cell[]} */
  const cells = [];
  for (let row = 1; row <= rows; row += 1) {
    for (let column = 1; column <= columns; column += 1) {
      if (taken.has(`${row} ${column}`) || next() < 0.08) continue;
      // A tall cell now and then, which a window of rows cuts through.
      const tall = next() < 0.15 ? between(next, 2, rows - row + 1) : 1;
      const deep = Math.max(1, Math.min(tall, rows - row + 1));
      let wide = next() < 0.15 ? between(next, 2, 3) : 1;
      wide = Math.min(wide, columns - column + 1);
      const free = (/** @type {number} */ across) => {
        for (let down = 0; down < deep; down += 1)
          if (taken.has(`${row + down} ${column + across}`)) return false;
        return true;
      };
      let across = 0;
      while (across < wide && free(across)) across += 1;
      for (let down = 0; down < deep; down += 1)
        for (let by = 0; by < across; by += 1)
          taken.add(`${row + down} ${column + by}`);
      cells.push({
        row,
        column,
        text: `r${row}c${column}`,
        ...(row <= headings ? { header: true } : {}),
        ...(deep > 1 ? { row_span: deep } : {}),
        ...(across > 1 ? { column_span: across } : {}),
      });
    }
  }
  return { rows, columns, header_rows: headings, cells };
}
