// What a screen reader is told of a reading: one region that stays for as long as
// the page does, so that what is put into it is spoken.

const region = document.createElement("div");
region.className = "away";
region.setAttribute("aria-live", "polite");
document.body.append(region);

/** @param {string} words */
export function announce(words) {
  region.textContent = words;
}
