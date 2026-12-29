/** Color themes. The choice is saved to the account and mirrored on this device for a fast start. */

import { paintStatusBar } from "./look";

export type Palette = "pearl" | "paper" | "ink" | "pop" | "ocean" | "sage" | "night";

export const PALETTES: { id: Palette; name: string; hint: string; swatch: [string, string, string, string] }[] = [
  // swatch: background, card, the love friend, text (for the picker preview only)
  { id: "pearl", name: "Pearl", hint: "Peach, rose and lilac", swatch: ["#fdf1f4", "#ffffff", "#f6c0d3", "#4a3b4f"] },
  { id: "paper", name: "Paper", hint: "Black on white", swatch: ["#f4f4f3", "#ffffff", "#e5484d", "#141414"] },
  { id: "ink", name: "Ink", hint: "White on black", swatch: ["#141414", "#232323", "#e5484d", "#f4f4f3"] },
  { id: "pop", name: "Mono pop", hint: "Black and white, one blue", swatch: ["#f5f5f4", "#ffffff", "#4b70ff", "#121212"] },
  { id: "ocean", name: "Ocean", hint: "Calm blues", swatch: ["#eef3f6", "#fbfcfd", "#f3c7c0", "#1d2a33"] },
  { id: "sage", name: "Sage", hint: "Soft greens", swatch: ["#f1f3ee", "#fcfdfb", "#e9c4c6", "#252a23"] },
  { id: "night", name: "Night", hint: "Dark with rose", swatch: ["#181516", "#252122", "#e9b3c2", "#f2eceb"] },
];

const KEY = "vie.palette";

export function savedPalette(): Palette {
  try {
    const value = localStorage.getItem(KEY) as Palette | null;
    return value && PALETTES.some((p) => p.id === value) ? value : "pearl";
  } catch {
    return "pearl";
  }
}

/** Repaint the app now, and remember it on this device. */
export function applyPalette(palette: Palette): void {
  const root = document.documentElement;
  if (palette === "pearl") root.removeAttribute("data-palette");
  else root.setAttribute("data-palette", palette);
  paintStatusBar();
  try {
    localStorage.setItem(KEY, palette);
  } catch {
    /* private mode */
  }
}
