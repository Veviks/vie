import { still } from "../friends";

/** Close a sheet. When it's being taken off the page, a copy slides away in its place, so it doesn't just vanish. */
export function leave(el: HTMLDialogElement | null): void {
  if (!el) return;
  if (el.isConnected || still()) {
    el.close();
    return;
  }
  const ghost = el.cloneNode(true) as HTMLDialogElement;
  const shade = document.createElement("div");
  shade.className = "sheet-shade";
  ghost.classList.add("sheet--leaving");
  ghost.inert = true;
  ghost.setAttribute("aria-hidden", "true");
  document.body.append(shade, ghost);
  const done = () => {
    ghost.remove();
    shade.remove();
  };
  ghost.addEventListener("animationend", (e) => e.target === ghost && done());
  window.setTimeout(done, 600);
}
