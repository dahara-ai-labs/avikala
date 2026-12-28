// Files dragged onto the window. While they are over it the page says where they
// go; dropped, they are given to the app. Nothing dropped ever opens a file or
// leaves the page, whatever it is.

/**
 * @param {Window} target
 * @param {object} options
 * @param {(on: boolean) => void} options.over Whether files are over the window.
 * @param {(files: File[]) => void} options.given
 */
export function watchDrops(target, { over, given }) {
  // Entered and left once for each part of the page that the files cross.
  let depth = 0;
  // A picture of the page itself, dragged, would look like a file.
  let ours = false;

  /** @param {DragEvent} event */
  const carries = (event) =>
    !ours && Boolean(event.dataTransfer?.types.includes("Files"));

  const end = () => {
    depth = 0;
    over(false);
  };

  target.addEventListener("dragstart", () => {
    ours = true;
  });
  target.addEventListener("dragend", () => {
    ours = false;
  });
  target.addEventListener("dragenter", (event) => {
    event.preventDefault();
    if (!carries(event)) return;
    depth += 1;
    over(true);
  });
  target.addEventListener("dragover", (event) => {
    event.preventDefault();
    if (event.dataTransfer)
      event.dataTransfer.dropEffect = carries(event) ? "copy" : "none";
  });
  target.addEventListener("dragleave", (event) => {
    if (!carries(event)) return;
    depth -= 1;
    if (depth <= 0) end();
  });
  target.addEventListener("drop", (event) => {
    event.preventDefault();
    const files = carries(event) ? [...(event.dataTransfer?.files ?? [])] : [];
    end();
    if (files.length) given(files);
  });
  // A drag given up outside the window says nothing; the next move does.
  target.addEventListener("mousemove", () => {
    if (depth) end();
  });
}
