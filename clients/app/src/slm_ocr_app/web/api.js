// The calls of the app's interface, each with the key of this start of the app
// (C313). The key comes in the fragment of the address, which a browser sends to no
// server; it is taken out of the address bar at once and kept for the tab.

const KEPT = "slm-ocr-key";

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
