/**
 * The intro in index.html shows from the very first paint. Once the app knows where to go,
 * it fades out, once the circle has drawn, the dot has landed and the words are in.
 */
const MIN_MS = 2300; // draw, pop, and the words fade in
let done = false;

export function finishIntro(): void {
  if (done) return;
  done = true;
  const el = document.getElementById("intro");
  if (!el) return;
  const wait = Math.max(0, MIN_MS - performance.now());
  window.setTimeout(() => {
    el.classList.add("intro--out");
    window.setTimeout(() => el.remove(), 600);
  }, wait);
}
