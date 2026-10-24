/** Color themes. The choice is saved to the account and mirrored on this device for a fast start. */

export type Palette = "pearl" | "paper" | "ink" | "pop" | "ocean" | "sage" | "night";

export const PALETTES: { id: Palette; name: string; hint: string; swatch: [string, string, string, string] }[] = [
  // swatch: background, card, accent, text (for the picker preview only)
  { id: "pearl", name: "Pearl", hint: "Soft pearl and rose", swatch: ["#f4f1f0", "#fdfcfb", "#f8e4e8", "#2c2627"] },
  { id: "paper", name: "Paper", hint: "Black on white", swatch: ["#f4f4f3", "#ffffff", "#ececea", "#141414"] },
  { id: "ink", name: "Ink", hint: "White on black", swatch: ["#0f0f0f", "#1b1b1b", "#262626", "#f4f4f3"] },
  { id: "pop", name: "Mono pop", hint: "Black and white, one blue", swatch: ["#f5f5f4", "#ffffff", "#2f5bff", "#121212"] },
  { id: "ocean", name: "Ocean", hint: "Calm blues", swatch: ["#eef3f6", "#fbfcfd", "#dcebf5", "#1d2a33"] },
  { id: "sage", name: "Sage", hint: "Soft greens", swatch: ["#f1f3ee", "#fcfdfb", "#e2ecd8", "#252a23"] },
  { id: "night", name: "Night", hint: "Dark with rose", swatch: ["#141213", "#1f1c1d", "#3b222a", "#f2eceb"] },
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
  const background = getComputedStyle(root).getPropertyValue("--background").trim();
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", background);
  try {
    localStorage.setItem(KEY, palette);
  } catch {
    /* private mode */
  }
}
