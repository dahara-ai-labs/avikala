// A table's grid as the browser draws it (C310): each row's places in order, a place
// that nothing was read for among them, the figures that stand to the right, and the
// cell an arrow key leads to. Nothing here touches the page.

/** @typedef {import("../types.js").Table} Table */

/**
 * @typedef {object} Place One cell of a row, or a place that nothing was read for.
 * @property {number} row From 1, where it starts.
 * @property {number} column From 1, where it starts.
 * @property {number} rowSpan
 * @property {number} columnSpan
 * @property {string} text
 * @property {boolean} header
 * @property {boolean} absent
 * @property {"col" | "colgroup" | "row" | "rowgroup"} [scope] Of a header cell.
 *
 * @typedef {{ number: number, head: boolean, closes: boolean, places: Place[] }} Row
 *   `head`: of the table's head. `closes`: the last of the header rows of a table
 *   that is drawn without one.
 * @typedef {{ row: number, column: number }} At A place of the grid.
 */

// More than the reader of tables gives (table_grid.py), so that nothing it made is
// left out here.
const MOST_ROWS = 10_000;
const MOST_COLUMNS = 200;

/** The most places of one table that are drawn (C321). */
export const MOST_PLACES = 2500;

/** @param {Table} table @param {number} row
 * @param {{ rowSpan: number, columnSpan: number }} place */
const scoped = (table, row, { rowSpan, columnSpan }) => {
  if (row <= table.header_rows) return columnSpan > 1 ? "colgroup" : "col";
  return rowSpan > 1 ? "rowgroup" : "row";
};

/**
 * The rows of `table`, each with its places from left to right. A table of more
 * places than `most` is cut after a whole row, and `cut` says how many rows are left
 * out.
 *
 * @param {Table} table
 * @param {number} [most]
 * @returns {{ rows: Row[], columns: number, cut: number }}
 */
export function layout(table, most = MOST_PLACES) {
  const height = Math.min(table.rows, MOST_ROWS);
  const columns = Math.min(table.columns, MOST_COLUMNS);
  const starting = new Map();
  for (const cell of table.cells) starting.set(`${cell.row} ${cell.column}`, cell);
  const taken = new Set();
  /** @type {Row[]} */
  const rows = [];
  let drawn = 0;
  for (let number = 1; number <= height; number += 1) {
    /** @type {Place[]} */
    const places = [];
    for (let column = 1; column <= columns; column += 1) {
      if (taken.has(`${number} ${column}`)) continue;
      const cell = starting.get(`${number} ${column}`);
      if (!cell) {
        const place = { row: number, column, rowSpan: 1, columnSpan: 1 };
        places.push({ ...place, text: "", header: false, absent: true });
        continue;
      }
      const rowSpan = Math.min(cell.row_span ?? 1, height - number + 1);
      let columnSpan = 1;
      const widest = Math.min(cell.column_span ?? 1, columns - column + 1);
      while (columnSpan < widest && !taken.has(`${number} ${column + columnSpan}`))
        columnSpan += 1;
      for (let down = 0; down < rowSpan; down += 1) {
        for (let across = 0; across < columnSpan; across += 1)
          taken.add(`${number + down} ${column + across}`);
      }
      const header = cell.header === true;
      const place = { row: number, column, rowSpan, columnSpan };
      places.push({
        ...place,
        text: cell.text,
        header,
        absent: false,
        ...(header ? { scope: scoped(table, number, place) } : {}),
      });
    }
    if (number > 1 && drawn + places.length > most) break;
    drawn += places.length;
    rows.push({ number, head: false, closes: false, places });
  }
  // A browser ends a span at the end of a table's head, and would then set values
  // under other columns: a table with a cell that reaches past its header rows has
  // no head of its own.
  const headed = rows
    .slice(0, table.header_rows)
    .every(({ number, places }) =>
      places.every((place) => number + place.rowSpan - 1 <= table.header_rows),
    );
  for (const row of rows) {
    row.head = headed && row.number <= table.header_rows;
    row.closes = !headed && row.number === table.header_rows;
  }
  for (const { places } of rows) {
    for (const place of places)
      place.rowSpan = Math.min(place.rowSpan, rows.length - place.row + 1);
  }
  return { rows, columns, cut: table.rows - rows.length };
}

// A number, as a document writes it: with a sign, brackets, a currency, a percent or
// the mark of a credit or a debit around its digits.
// A space among the digits parts thousands, and nothing else.
const FIGURE =
  /^\(?[+−–-]?\s?(?:(?:[€$£¥₹]|[A-Z]{3})\s?)?[+−-]?\d(?:(?:[\d.,'’]|\s(?=\d{3}(?!\d)))*\d)?\)?\s?(?:%|‰|[€$£¥₹]|[A-Z]{3}|CR|DR|Cr|Dr)?$/;

/** Whether `text` is a figure, to be set to the right. @param {string} text */
export const isFigure = (text) => text.length <= 40 && FIGURE.test(text);

/** The columns most of whose cells are figures. @param {Table} table */
export function figureColumns(table) {
  /** @type {Map<number, { all: number, figures: number }>} */
  const counted = new Map();
  for (const cell of table.cells) {
    if (cell.header || !cell.text) continue;
    const column = cell.column + (cell.column_span ?? 1) - 1;
    const seen = counted.get(column) ?? { all: 0, figures: 0 };
    seen.all += 1;
    if (isFigure(cell.text)) seen.figures += 1;
    counted.set(column, seen);
  }
  return new Set(
    [...counted]
      .filter(([, seen]) => seen.figures / seen.all > 0.6)
      .map(([column]) => column),
  );
}

/**
 * The first column of a row whose cell starts in that row, or the one after the
 * last where cells from above fill it.
 *
 * @param {Table} table
 * @param {number} row
 */
export function entered(table, row) {
  const above = new Set();
  for (const cell of table.cells) {
    if (cell.row >= row || cell.row + (cell.row_span ?? 1) <= row) continue;
    for (let across = 0; across < (cell.column_span ?? 1); across += 1)
      above.add(cell.column + across);
  }
  let column = 1;
  while (column <= table.columns && above.has(column)) column += 1;
  return column;
}

/**
 * The cell that covers a place, whether or not it starts there.
 *
 * @param {Row[]} rows
 * @param {number} row
 * @param {number} column
 * @returns {Place | undefined}
 */
export function covering(rows, row, column) {
  for (let number = Math.min(row, rows.length); number >= 1; number -= 1) {
    const found = rows[number - 1].places.find(
      (place) =>
        place.column <= column &&
        column < place.column + place.columnSpan &&
        row < place.row + place.rowSpan,
    );
    if (found) return found;
  }
  return undefined;
}

/**
 * Where an arrow key, Home or End leads from a place, or null for another key. The
 * place is kept where there is nothing further, and its row is kept through a cell
 * that covers several, so that the way back is the same.
 *
 * @param {Row[]} rows
 * @param {At} from
 * @param {string} key
 * @param {boolean} [whole] With Control or Command: Home and End of the whole table.
 * @returns {At | null}
 */
export function move(rows, from, key, whole = false) {
  const here = covering(rows, from.row, from.column);
  const columns = Math.max(
    ...rows.flatMap((row) => row.places.map((p) => p.column + p.columnSpan - 1)),
  );
  const [row, column] = [from.row, from.column];
  const ways = {
    ArrowLeft: () => [row, (here?.column ?? column) - 1],
    ArrowRight: () => [row, here ? here.column + here.columnSpan : column + 1],
    ArrowUp: () => [(here?.row ?? row) - 1, column],
    ArrowDown: () => [here ? here.row + here.rowSpan : row + 1, column],
    Home: () => [whole ? 1 : row, 1],
    End: () => [whole ? rows.length : row, columns],
  };
  if (!Object.hasOwn(ways, key)) return null;
  const [down, across] = ways[/** @type {keyof typeof ways} */ (key)]();
  const found = covering(rows, down, across);
  if (!found) return { row, column };
  // To the left and to the end, a cell that covers several is entered at its start.
  const start = key === "ArrowLeft" || key === "End";
  return { row: down, column: start ? found.column : across };
}

/**
 * The headings and the rows from `from` to `to` of a table, each with what stands
 * in it: a cell that begins above and reaches into them begins at their first.
 *
 * @param {Row[]} rows All of them, from 1.
 * @param {number} headings
 * @param {{ from: number, to: number }} window
 * @returns {Row[]}
 */
export function windowed(rows, headings, { from, to }) {
  const shown = rows.filter(
    (row) => row.number <= headings || (row.number >= from && row.number <= to),
  );
  const numbers = new Set(shown.map((row) => row.number));
  return shown.map((row) => {
    const places = [...row.places];
    if (row.number === from) {
      for (const above of rows.slice(0, from - 1)) {
        if (numbers.has(above.number)) continue;
        for (const place of above.places) {
          if (place.row + place.rowSpan > from)
            places.push({
              ...place,
              row: from,
              rowSpan: place.row + place.rowSpan - from,
            });
        }
      }
      places.sort((a, b) => a.column - b.column);
    }
    return {
      ...row,
      places: places.map((place) => {
        let rowSpan = 0;
        while (rowSpan < place.rowSpan && numbers.has(place.row + rowSpan))
          rowSpan += 1;
        return rowSpan === place.rowSpan ? place : { ...place, rowSpan };
      }),
    };
  });
}
