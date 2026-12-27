// The calls of the app's interface, each with the key of this start of the app
// (C313). The key comes in the fragment of the address, which a browser sends to no
// server; it is taken out of the address bar at once and kept for the tab.

const KEPT = "slm-ocr-key";

/**
 * The key, from the address or from what the tab kept, or null.
 *
 * @param {{ hash: string, pathname: string, search: string }} location
 * @param {Pick<History, "state" | "replaceState">} history
 * @param {Pick<Storage, "getItem" | "setItem">} storage
 * @returns {string | null}
 */
export function takeKey(location, history, storage) {
  const given = new URLSearchParams(location.hash.slice(1)).get("token");
  if (!given) return storage.getItem(KEPT);
  storage.setItem(KEPT, given);
  history.replaceState(history.state, "", location.pathname + location.search);
  return given;
}

/**
 * What `GET /api/state` says, or why there is nothing to say.
 *
 * @param {string | null} key
 * @param {typeof fetch} send The page's `fetch`, or a test's.
 * @returns {Promise<import("./state.js").Known>}
 */
export async function askState(key, send) {
  if (!key) return { kind: "no_key" };
  try {
    const answer = await send("/api/state", {
      headers: { Authorization: `Bearer ${key}` },
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (answer.status === 401) return { kind: "no_key" };
    if (!answer.ok) return { kind: "gone" };
    return { kind: "state", state: await answer.json() };
  } catch {
    return { kind: "gone" };
  }
}
