// What an answer changes is drawn only once a press is over. A press goes to what
// is under it when it is let go, so a list that moved meanwhile would lose it.

// How long a pointer may stay down before the drawing goes on without it: one that
// is let go where the page does not hear of it must not stop the page.
const LONGEST = 1500;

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
  let longest;
  const over = () => {
    if (!down) return;
    down = false;
    clearTimeout(longest);
    // Only after the click, which follows the letting go.
    setTimeout(() => {
      if (!waiting || down) return;
      waiting = false;
      draw();
    });
  };
  const options = { capture: true, signal };
  addEventListener(
    "pointerdown",
    () => {
      down = true;
      clearTimeout(longest);
      longest = setTimeout(over, LONGEST);
    },
    options,
  );
  for (const type of ["pointerup", "pointercancel", "dragend", "contextmenu"])
    addEventListener(type, over, options);
  addEventListener("blur", over, { signal });
  return () => {
    if (down) waiting = true;
    else draw();
  };
}
