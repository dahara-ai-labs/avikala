// What an answer changes is drawn only once a press is over. A press goes to what
// is under it when it is let go, or, after a tap, when its click is dispatched,
// which is a task of its own: a list that moved meanwhile would lose it.

// How long a pointer may stay down before the drawing goes on without it: one that
// is let go where the page does not hear of it must not stop the page.
const LONGEST = 1500;

// How long after a pointer is let go its click may still be to come. No click
// comes of a press that is let go elsewhere.
const CLICK = 400;

/**
 * `draw`, held back while a pointer is down.
 *
 * @param {() => void} draw
 * @param {AbortSignal} signal Ends the listening.
 * @returns {() => void}
 */
export function afterPress(draw, signal) {
  let down = false;
  let waiting = false;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let end;
  const over = () => {
    if (!down) return;
    down = false;
    clearTimeout(end);
    // In a task of its own, after the click's own listeners.
    setTimeout(() => {
      if (!waiting || down) return;
      waiting = false;
      draw();
    });
  };
  /** @param {number} ms */
  const overIn = (ms) => {
    clearTimeout(end);
    end = setTimeout(over, ms);
  };
  const options = { capture: true, signal };
  addEventListener(
    "pointerdown",
    () => {
      down = true;
      overIn(LONGEST);
    },
    options,
  );
  addEventListener(
    "pointerup",
    () => {
      if (down) overIn(CLICK);
    },
    options,
  );
  for (const type of ["click", "auxclick", "pointercancel", "dragend", "contextmenu"])
    addEventListener(type, over, options);
  addEventListener("blur", over, { signal });
  return () => {
    if (down) waiting = true;
    else draw();
  };
}
