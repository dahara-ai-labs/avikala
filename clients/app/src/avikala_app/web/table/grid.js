// A table's grid as the browser draws it (C310): each row's places in order, a place
// that nothing was read for among them, the figures that stand to the right, and the
// cell an arrow key leads to. Nothing here touches the page.

/** @typedef {import("../types.js").Table} Table */

/**
 * @typedef {object} Place One cell of a row, or a place that nothing was read for.
 * @property {number} row From 1, where it starts.
 * @property {number} [start] Where it is drawn, where that is not its own row: the
 *   first row shown of a cell that began above a table shown in part.
 * @property {number} [drawn] The rows it is drawn over, where not all it covers
 *   are shown.
 * @property {number} column From 1, where it starts.
 * @property {number} rowSpan
 * @property {number} columnSpan
 * @property {string} text
 * @property {import("../types.js").CellPart[]} [parts]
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
        ...(cell.parts ? { parts: cell.parts } : {}),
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

/**
 * What of a cell's text says whether it is a figure: what is printed in its line
 * and not struck out, so that a note's mark or a struck amount beside a figure does
 * not move it from the figures. All of it where nothing else is left.
 *
 * @param {{ text: string, parts?: import("../types.js").CellPart[] }} cell
 */
export function figureText({ text, parts }) {
  const plain = parts
    ?.filter((part) => !part.position && !part.struck)
    .map((part) => part.text)
    .join("")
    .trim();
  return plain || (parts ? parts.map((part) => part.text).join("") : text);
}

/** @typedef {import("../types.js").CellPart} CellPart */

/**
 * The pieces of a cell that is printed in part raised, lowered or struck out, cut
 * after `most` characters, each with what a screen reader is told before and after
 * it: what is drawn so is not said so.
 *
 * @param {CellPart[]} parts
 * @param {number} most
 */
export function spoken(parts, most) {
  let room = most;
  let left = 0;
  const pieces = [];
  for (const [at, part] of parts.entries()) {
    const text = part.text.slice(0, room);
    room -= text.length;
    left += part.text.length - text.length;
    if (!text) continue;
    const struck = part.struck === true;
    const next = parts[at + 1];
    const before = [
      struck && !parts[at - 1]?.struck ? "struck out" : "",
      part.position ?? "",
    ]
      .filter(Boolean)
      .join(" ");
    const after = [
      // A figure that follows would else be read on as part of the raised one.
      part.position && next && !next.position && /^\d/.test(next.text) ? "then" : "",
      struck && next && !next.struck ? "end of struck text" : "",
    ]
      .filter(Boolean)
      .join(", ");
    pieces.push({
      text,
      position: part.position,
      struck,
      before: before ? ` ${before} ` : "",
      after: after ? ` ${after} ` : "",
    });
  }
  return { pieces, left };
}

/** The columns most of whose cells are figures. @param {Table} table */
export function figureColumns(table) {
  /** @type {Map<number, { all: number, figures: number }>} */
  const counted = new Map();
  for (const cell of table.cells) {
    if (cell.header || !cell.text) continue;
    const column = cell.column + (cell.column_span ?? 1) - 1;
    const seen = counted.get(column) ?? { all: 0, figures: 0 };
    seen.all += 1;
    if (isFigure(figureText(cell))) seen.figures += 1;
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

/** @typedef {import("../types.js").Cell} Cell */

/**
 * The cell of a table that a place belongs to: the one that starts there, or else
 * the one that covers it; none in a place that nothing was read for. The server
 * takes a change by the same rule.
 *
 * @param {Table} table
 * @param {number} row
 * @param {number} column
 * @returns {Cell | undefined}
 */
export function cellAt(table, row, column) {
  return (
    table.cells.find((cell) => cell.row === row && cell.column === column) ??
    table.cells.find(
      (cell) =>
        cell.row <= row &&
        row < cell.row + (cell.row_span ?? 1) &&
        cell.column <= column &&
        column < cell.column + (cell.column_span ?? 1),
    )
  );
}

/**
 * What a column is headed: the words of the heading cells over it, from the top, or
 * "" where none are. A cell over all the columns is a title and names none.
 *
 * @param {Table} table
 * @param {number} column
 * @param {(cell: Cell) => string} [said] What a cell says now.
 */
export function columnName(table, column, said = (cell) => cell.text) {
  /** @type {string[]} */
  const words = [];
  for (let row = 1; row <= table.header_rows; row += 1) {
    const cell = cellAt(table, row, column);
    if (!cell || (cell.column_span ?? 1) >= Math.max(2, table.columns)) continue;
    const text = said(cell).trim();
    if (text && !words.includes(text)) words.push(text);
  }
  return words.join(" ");
}

/**
 * The name of a place (C317): where its cell starts in what was read. Whatever is
 * shown of a table, chosen in it or changed, is named so.
 *
 * @param {Table} table
 * @param {number} row
 * @param {number} column
 * @returns {At}
 */
export function home(table, row, column) {
  const cell = cellAt(table, row, column);
  return cell ? { row: cell.row, column: cell.column } : { row, column };
}

/** A row added after the last, told from the others that are.
 * @param {string[]} ids Of all of them, in order. @param {string} id */
export const ofThoseAfter = (ids, id) =>
  ids.length > 1
    ? `added row ${ids.indexOf(id) + 1} of ${ids.length}, after the last`
    : "the row after the last";

/** Where an added row stands, in words: by the row it is before, or, of one
 * before no row, after the last.
 * @param {Table | undefined} table @param {number} before */
export const standsAt = (table, before) =>
  table && before > table.rows ? "after the last row" : `before row ${before}`;

/**
 * The columns that a row added before `before` has cells of its own in: all but
 * those that a cell which spans rows runs through.
 *
 * @param {Table} table
 * @param {number} before
 */
export function freeColumns(table, before) {
  const through = new Set();
  for (const cell of table.cells) {
    if (!cell.row_span) continue;
    if (cell.row >= before || before >= cell.row + cell.row_span) continue;
    for (let across = 0; across < (cell.column_span ?? 1); across += 1)
      through.add(cell.column + across);
  }
  return Array.from({ length: table.columns }, (_, at) => at + 1).filter(
    (column) => !through.has(column),
  );
}

/**
 * @typedef {object} Chosen A chosen place of one table of a part.
 * @property {number} block
 * @property {number} row Where its cell starts; of an added row, the row it
 *   stands before.
 * @property {number} column
 * @property {string} [added] The added row.
 * @property {At} [via] Where in a cell that covers several places the arrows are.
 */

/**
 * A choice as it is held: by the one name of its place, whatever it was asked for
 * by. Of a row that was added, the column is one the row has a cell in, and a row
 * that was taken out leaves the choice where it stood.
 *
 * @param {Table} table
 * @param {Chosen} chosen
 * @param {{ id: string, before: number }[]} added The rows added to the table.
 * @returns {Chosen}
 */
export function placeIn(table, chosen, added) {
  const { block, row, column } = chosen;
  if (chosen.added !== undefined) {
    const found = added.find((one) => one.id === chosen.added);
    if (!found)
      return placeIn(table, { block, row: Math.min(row, table.rows), column }, added);
    const free = freeColumns(table, found.before);
    return {
      block,
      row: found.before,
      column: free.includes(column) ? column : (free[0] ?? column),
      added: chosen.added,
    };
  }
  // After the last column stands what says of a row that cells from above fill.
  if (column > table.columns) return { block, row, column };
  const at = home(table, row, column);
  const asked = chosen.via ?? { row, column };
  const own = home(table, asked.row, asked.column);
  const via =
    own.row === at.row &&
    own.column === at.column &&
    (asked.row !== at.row || asked.column !== at.column)
      ? { row: asked.row, column: asked.column }
      : undefined;
  return { block, ...at, ...(via ? { via } : {}) };
}

/**
 * The cell drawn over a place, whether or not it starts there.
 *
 * @param {Row[]} rows All of a table's, or those shown of it, in order.
 * @param {number} row
 * @param {number} column
 * @returns {Place | undefined}
 */
export function covering(rows, row, column) {
  let last = Math.min(Math.floor(row), rows.length) - 1;
  // Rows that are left out stand after their number.
  while (last + 1 < rows.length && rows[last + 1].number <= row) last += 1;
  while (last >= 0 && rows[last].number > row) last -= 1;
  for (let at = last; at >= 0; at -= 1) {
    const found = rows[at].places.find(
      (place) =>
        place.column <= column &&
        column < place.column + place.columnSpan &&
        place.row <= row &&
        row < place.row + place.rowSpan,
    );
    if (found) return found;
  }
  return undefined;
}

/**
 * Where an arrow key, Home or End leads from a place, or null for another key. The
 * place is kept where there is nothing further, and its row is kept through a cell
 * that covers several, so that the way back is the same. It leads only to rows that
 * are shown.
 *
 * @param {Row[]} rows
 * @param {At} from
 * @param {string} key
 * @param {boolean} [whole] With Control or Command: Home and End of the whole table.
 * @returns {At | null}
 */
export function move(rows, from, key, whole = false) {
  const numbers = rows.map((row) => row.number);
  const columns = Math.max(
    ...rows.flatMap((row) => row.places.map((p) => p.column + p.columnSpan - 1)),
  );
  const { column } = from;
  /** @param {Place} place */
  const holds = (place) => (/** @type {number} */ number) =>
    number >= place.row && number < place.row + place.rowSpan;
  let { row } = from;
  // A cell named by a row that is not shown is stood in at the first shown row
  // that it covers.
  if (!numbers.includes(row)) {
    row =
      numbers.find((number) => {
        const place = covering(rows, number, column);
        return place && holds(place)(from.row);
      }) ?? row;
  }
  const here = covering(rows, row, column);
  const top = here ? (numbers.find(holds(here)) ?? row) : row;
  const end = here ? here.row + here.rowSpan : row + 1;
  const ways = {
    ArrowLeft: () => [row, (here?.column ?? column) - 1],
    ArrowRight: () => [row, here ? here.column + here.columnSpan : column + 1],
    ArrowUp: () => [numbers.findLast((number) => number < top), column],
    ArrowDown: () => [numbers.find((number) => number >= end), column],
    Home: () => [whole ? numbers[0] : row, 1],
    End: () => [whole ? numbers.at(-1) : row, columns],
  };
  if (!Object.hasOwn(ways, key)) return null;
  const [down, across] = ways[/** @type {keyof typeof ways} */ (key)]();
  const found = down === undefined ? undefined : covering(rows, down, across ?? column);
  if (!found || down === undefined || across === undefined) return { row, column };
  // To the left and to the end, a cell that covers several is entered at its start.
  const start = key === "ArrowLeft" || key === "End";
  return { row: down, column: start ? found.column : across };
}

/**
 * Where an arrow key, Home or End leads in a table with rows that were added: an
 * added row is a row of the grid like any other, between the row it stands before
 * and the one above it.
 *
 * @param {Row[]} rows Those that are drawn.
 * @param {{ id: string, before: number, columns: number[] }[]} added Those drawn,
 *   in the order they are drawn, with the columns they have cells in.
 * @param {At & { added?: string }} from
 * @param {string} key
 * @param {boolean} [whole]
 * @returns {(At & { added?: string }) | null}
 */
export function stepped(rows, added, from, key, whole = false) {
  if (!added.length) return move(rows, from, key, whole);
  /** @type {Map<number, typeof added>} */
  const before = new Map();
  for (const one of added)
    before.set(one.before, [...(before.get(one.before) ?? []), one]);
  // An added row is numbered between the rows it stands between, and a cell that
  // ends above it ends before its number.
  /** @type {Map<string, number>} */
  const numbers = new Map();
  const ends = (/** @type {Place} */ place) => {
    const end = place.row + place.rowSpan;
    const here = before.get(end)?.length ?? 0;
    return here ? end - here / (here + 1) : end;
  };
  const inserted = (/** @type {number} */ number) =>
    (before.get(number) ?? []).map(({ id, columns }, at, all) => {
      const line = number - 1 + (at + 1) / (all.length + 1);
      numbers.set(id, line);
      const rowSpan = 1 / (2 * all.length + 2);
      return /** @type {Row} */ ({
        number: line,
        head: false,
        closes: false,
        places: columns.map((column) => ({
          row: line,
          column,
          rowSpan,
          columnSpan: 1,
          text: "",
          header: false,
          absent: false,
          added: id,
        })),
      });
    });
  const last = rows.at(-1)?.number ?? 0;
  const grid = [
    ...rows.flatMap((row) => [
      ...inserted(row.number),
      {
        ...row,
        places: row.places.map((place) => ({
          ...place,
          rowSpan: ends(place) - place.row,
        })),
      },
    ]),
    ...inserted(last + 1),
  ];
  const start =
    from.added === undefined
      ? from
      : { row: numbers.get(from.added) ?? from.row, column: from.column };
  const next = move(grid, start, key, whole);
  if (!next) return null;
  const found = /** @type {(Place & { added?: string }) | undefined} */ (
    covering(grid, next.row, next.column)
  );
  if (found?.added !== undefined) {
    const one = added.find((each) => each.id === found.added);
    return { row: one?.before ?? from.row, column: next.column, added: found.added };
  }
  // A cell that runs through an added row is entered where it starts.
  if (!Number.isInteger(next.row))
    return found ? { row: found.row, column: found.column } : from;
  return next;
}

/**
 * The headings and the rows from `from` to `to` of a table, each with what stands
 * in it: a cell that begins above and reaches into them is drawn from their first.
 * Each cell keeps its own row.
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
  const numbers = shown.map((row) => row.number);
  const drawnAt = new Set(numbers);
  return shown.map((row) => {
    const places = [...row.places];
    if (row.number === from) {
      for (const above of rows.slice(0, from - 1)) {
        if (drawnAt.has(above.number)) continue;
        for (const place of above.places) {
          if (place.row + place.rowSpan > from) places.push(place);
        }
      }
      places.sort((a, b) => a.column - b.column);
    }
    return {
      ...row,
      places: places.map((place) => {
        const start = Math.max(place.row, row.number);
        const drawn = numbers.filter(
          (number) => number >= start && number < place.row + place.rowSpan,
        ).length;
        const own = start === place.row;
        if (own && drawn === place.rowSpan) return place;
        return { ...place, ...(own ? {} : { start }), drawn };
      }),
    };
  });
}
