// The calls of the app's interface, each with the key of this start of the app
// (C313). The key comes in the fragment of the address, which a browser sends to no
// server; it is taken out of the address bar at once and kept for the tab.

const KEPT = "avikala-key";

/**
 * The key, from the address or from what the tab kept, or null. The key is taken
 * out of the address; what else the fragment says is kept.
 *
 * @param {{ hash: string, pathname: string, search: string }} location
 * @param {Pick<History, "state" | "replaceState">} history
 * @param {Pick<Storage, "getItem" | "setItem">} storage
 * @returns {string | null}
 */
export function takeKey(location, history, storage) {
  const said = new URLSearchParams(location.hash.slice(1));
  const given = said.get("token");
  if (!given) return storage.getItem(KEPT);
  storage.setItem(KEPT, given);
  said.delete("token");
  const rest = said.size ? `#${said}` : "";
  history.replaceState(history.state, "", location.pathname + location.search + rest);
  return given;
}

/** @param {string} key @returns {RequestInit} */
const asking = (key) => ({
  headers: { Authorization: `Bearer ${key}` },
  cache: "no-store",
  referrerPolicy: "no-referrer",
});

/**
 * What a call answers, or why there is nothing: no key, nothing there, or an app
 * that does not answer.
 *
 * @template T
 * @param {string | null} key
 * @param {typeof fetch} send The page's `fetch`, or a test's.
 * @param {string} path
 * @returns {Promise<{ kind: "ok", value: T } | { kind: "no_key" | "missing" | "gone" }>}
 */
export async function ask(key, send, path) {
  if (!key) return { kind: "no_key" };
  try {
    const answer = await send(path, asking(key));
    if (answer.status === 401) return { kind: "no_key" };
    if (answer.status === 404) return { kind: "missing" };
    if (!answer.ok) return { kind: "gone" };
    return { kind: "ok", value: await answer.json() };
  } catch {
    return { kind: "gone" };
  }
}

/** The path of a document's calls. @param {string} id */
export const documentPath = (id) => `/api/documents/${encodeURIComponent(id)}`;

/**
 * A page's picture that cannot be had: `gone`, `changed` or `failed`; or nothing
 * can, as the app has `stopped` or no longer takes the key (`no_key`).
 */
export class PictureFailure extends Error {
  /** @param {string} reason */
  constructor(reason) {
    super(reason);
    this.reason = reason;
  }
}

/**
 * The picture of a page, about `width` pixels wide. An image element cannot send the
 * key, so the picture is fetched and shown from memory (C313).
 *
 * @param {string | null} key
 * @param {typeof fetch} send
 * @param {string} id
 * @param {number} page
 * @param {number} width
 * @param {AbortSignal} [signal]
 * @param {boolean} [again] Ask once more for a page that could not be drawn.
 * @returns {Promise<Blob>}
 */
export async function fetchPicture(key, send, id, page, width, signal, again = false) {
  const asked = `width=${width}${again ? "&again=1" : ""}`;
  const path = `${documentPath(id)}/pages/${page}/image?${asked}`;
  const answer = await send(path, { ...asking(key ?? ""), signal }).catch(() => {
    throw new PictureFailure("stopped");
  });
  if (!answer.ok) {
    if (answer.status === 401) throw new PictureFailure("no_key");
    // Nothing is drawn while it stops.
    if (answer.status === 503) throw new PictureFailure("stopped");
    const said = answer.status === 410 ? await answer.json() : {};
    throw new PictureFailure(said.error ?? "failed");
  }
  return answer.blob();
}

/**
 * What `GET /api/state` says, or why there is nothing to say.
 *
 * @param {string | null} key
 * @param {typeof fetch} send The page's `fetch`, or a test's.
 * @returns {Promise<import("./state.js").Known>}
 */
export async function askState(key, send) {
  const found =
    /** @type {Awaited<ReturnType<typeof ask<import("./state.js").ServerState>>>} */ (
      await ask(key, send, "/api/state")
    );
  if (found.kind === "ok") return { kind: "state", state: found.value };
  return { kind: found.kind === "no_key" ? "no_key" : "gone" };
}

// As much of a name as a header holds; the app shows no more.
const NAME = 500;
// Half of a character, which cannot be written into a header.
const HALF = /[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/g;

/**
 * Give a document to the app: its bytes as the request's body, and its name in a
 * header (the interface of the milestone 14 breakdown).
 *
 * @param {string | null} key
 * @param {typeof fetch} send
 * @param {File} file
 * @param {string[]} [unsaved] The IDs of the documents of which the page holds a
 *   change that is not saved, which the app does not know of.
 * @param {import("./language/chosen.js").Said} [named] Its language, as it was
 *   chosen where documents are given.
 * @returns {Promise<{ kind: "ok", id: string, held?: import("./types.js").HeldBack }
 *   | { kind: "refused", error: import("./types.js").DocumentError }
 *   | { kind: "no_key" | "gone" }>}
 */
export async function upload(key, send, file, unsaved = [], named = undefined) {
  if (!key) return { kind: "no_key" };
  const name = [...file.name.replace(HALF, "\ufffd")].slice(0, NAME).join("");
  const sent = asking(key);
  try {
    const answer = await send("/api/documents", {
      ...sent,
      method: "POST",
      headers: {
        ...sent.headers,
        "Content-Type": "application/octet-stream",
        "X-Document-Name": encodeURIComponent(name),
        ...(unsaved.length ? { "X-Document-Unsaved": unsaved.join(",") } : {}),
        ...(named ? { "X-Document-Language": named.language } : {}),
        ...(named?.remembered ? { "X-Document-Language-Remembered": "1" } : {}),
      },
      body: file,
    });
    if (answer.status === 401) return { kind: "no_key" };
    const said = await answer.json();
    if (answer.ok)
      return { kind: "ok", id: said.id, ...(said.held ? { held: said.held } : {}) };
    return said.error?.code ? { kind: "refused", error: said.error } : { kind: "gone" };
  } catch {
    return { kind: "gone" };
  }
}

/**
 * Ask the app to change something: stop a reading, read again, delete, name a
 * language.
 *
 * @param {string | null} key
 * @param {typeof fetch} send
 * @param {"POST" | "PUT" | "DELETE"} method
 * @param {string} path
 * @param {unknown} [body]
 * @returns {Promise<{ kind: "ok" | "no_key" | "missing" | "elsewhere" | "stale" | "gone" }
 *   | { kind: "failed", message: string }>} `stale`: what it was asked from does not
 *   stand any more.
 */
export async function act(key, send, method, path, body = undefined) {
  if (!key) return { kind: "no_key" };
  try {
    const sent = asking(key);
    const answer = await send(path, {
      ...sent,
      method,
      ...(body === undefined
        ? {}
        : {
            headers: { ...sent.headers, "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }),
    });
    if (answer.ok) return { kind: "ok" };
    if (answer.status === 401) return { kind: "no_key" };
    if (answer.status === 404) return { kind: "missing" };
    if (answer.status === 409) return { kind: "elsewhere" };
    if (answer.status === 412) return { kind: "stale" };
    const said = await answer.json();
    return { kind: "failed", message: String(said.error ?? "") };
  } catch {
    return { kind: "gone" };
  }
}

/** Whether the app was started to keep nothing once it stops, as the server
 * wrote it into the page. */
export const forgets = () =>
  globalThis.document
    ?.querySelector('meta[name="avikala-app-keeps"]')
    ?.getAttribute("content") === "until_stopped";

/** What is said where the app cannot come back to what is not saved. */
export const NOT_TO_BE_SAVED =
  "The app was started with --forget, so what it held is removed with it, and what you changed cannot be saved. Copy what you need from this page before you close it.";

/** What is said of such an app that no longer answers, of what this page shows.
 * @param {boolean} another Whether it is another start that answers.
 * @param {boolean} unsaved */
export function forgotten(another, unsaved) {
  if (unsaved) return NOT_TO_BE_SAVED;
  const gone = another ? "The app was started again" : "The app has stopped";
  return `${gone}. It was started with --forget, so what you see here is all that is left of it.`;
}

/** How to start the app again so that this tab can go on with it: on its own
 * port, which only this page's address has, and with no tab of its own, as the
 * printed address is to be pasted into this one. */
export const sameAgain = (app = appCommand()) =>
  `${app} --port ${globalThis.location?.port} --no-open`;

/** How the app is started where this page came from, as the server wrote it into
 * the page: it is said also once the app no longer answers. */
export const appCommand = () =>
  globalThis.document
    ?.querySelector('meta[name="avikala-app-command"]')
    ?.getAttribute("content") ?? "avikala app";
