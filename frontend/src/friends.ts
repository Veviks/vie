/** The friends: their faces for how it's going, and how each one moves. Pure numbers and paths. */

export type AreaKey = "money" | "body" | "mind" | "love" | "work" | "home";

export const AREA_NAMES: Record<AreaKey, string> = { money: "Money", body: "Body", mind: "Mind", love: "Love", work: "Work", home: "Home" };

export type Face = { brow: string; joy: string; mouth: string; eye: number };

/** From a hard day (0) to delighted (4). */
export const FACES: Face[] = [
  { brow: "M-26 -11L-12 -16M26 -11L12 -16", joy: "", mouth: "M-8 25Q0 16 8 25", eye: 7.5 },
  { brow: "M-25 -12L-13 -15M25 -12L13 -15", joy: "", mouth: "M-7 21Q0 18 7 21", eye: 8 },
  { brow: "", joy: "", mouth: "M-7 20Q0 24 7 20", eye: 8.5 },
  { brow: "", joy: "", mouth: "M-11 17Q0 31 11 17", eye: 8.5 },
  { brow: "", joy: "M-24 5Q-17 -7 -10 5M10 5Q17 -7 24 5", mouth: "M-12 16Q0 19 12 16Q10 33 0 33Q-10 33 -12 16Z", eye: 0.01 },
];
export const ASLEEP: Face = { brow: "", joy: "", mouth: "M-6 20Q0 24 6 20", eye: 1.4 };
export const RESTING: Face = { brow: "", joy: "M-24 3Q-17 9 -10 3M10 3Q17 9 24 3", mouth: "M-6 20Q0 23 6 20", eye: 0.01 };
export const SPARK =
  "M58 -62Q60 -52 70 -50Q60 -48 58 -38Q56 -48 46 -50Q56 -52 58 -62ZM-64 -44Q-62.5 -37 -56 -36Q-62.5 -35 -64 -28Q-65.5 -35 -72 -36Q-65.5 -37 -64 -44Z";

type Move = { x: number; y: number; r: number; kx: number; ky: number };

/** What each one does when it's happy: a coin flip, a hop, a drift, a heartbeat. */
const ACTS: ((t: number, e: number) => Move)[] = [
  (t, e) => {
    const u = (t % 5.2) / 1.1;
    const k = u < 1 ? Math.abs(Math.cos(Math.PI * 2 * (u * u * (3 - 2 * u)))) : 1;
    return { x: 0, y: u < 1 ? -9 * e * Math.sin(Math.PI * u) : 0, r: 0, kx: 1 - e * (1 - Math.max(0.08, k)), ky: 1 };
  },
  (t, e) => {
    const u = (t % 3.4) / 0.52;
    const n = Math.floor(u);
    const h = n < 3 ? Math.sin(Math.PI * (u - n)) * [1, 0.75, 0.4][n] : 0;
    const land = n < 4 && h < 0.25 ? 0.25 - h : 0;
    return { x: 0, y: -22 * e * h, r: 0, kx: 1 + e * (0.32 * land - 0.05 * h), ky: 1 - e * (0.4 * land - 0.07 * h) };
  },
  (t, e) => ({
    x: 15 * e * Math.sin(t * 0.55),
    y: 4 * e * Math.sin(t * 0.8),
    r: 2.5 * e * Math.sin(t * 0.55 + 1),
    kx: 1 + 0.02 * e * Math.sin(t * 0.8),
    ky: 1 - 0.02 * e * Math.sin(t * 0.8),
  }),
  (t, e) => {
    const u = t % 1.5;
    const beat = (c: number) => Math.exp(-Math.pow((u - c) / 0.085, 2));
    const k = 1 + e * (0.13 * beat(0.2) + 0.08 * beat(0.5));
    return { x: 0, y: 0, r: 0, kx: k, ky: k };
  },
];
const ACT_OF: Record<AreaKey, number> = { money: 0, body: 1, mind: 2, love: 3, work: 1, home: 2 };
const ORDER: AreaKey[] = ["money", "body", "mind", "love", "work", "home"];

export type Pose = { body: string; look: string; eye: number; awake: boolean; shade: number };

export const faceFor = (level: number, asleep = false): Face => (asleep ? ASLEEP : FACES[Math.max(0, Math.min(4, Math.round(level)))]);

/** Where everything is at second `t`. `size` is 0-1: how full it is. */
export function pose(area: AreaKey, t: number, o: { level: number; size?: number; lively?: number; asleep?: boolean }): Pose {
  const i = ORDER.indexOf(area);
  const { level, size = 1, lively = 0, asleep = false } = o;
  const own = level >= 3 ? 1 : level === 2 ? 0.55 : 0.15;
  const energy = asleep ? 0 : own + (1 - own) * lively;
  const a = ACTS[ACT_OF[area]](t + i * 0.7, energy);
  const breath = Math.sin(t * (asleep ? 1.1 : 1.9) + i * 1.4);
  const droop = !asleep && level < 2 ? 1 - lively : 0;
  const s = 0.7 + 0.3 * size + 0.06 * lively;
  const sx = s * (1 + 0.022 * breath) * a.kx;
  const sy = s * (1 - 0.022 * breath - 0.03 * droop) * a.ky;
  const blink = !asleep && (t + i * 1.7) % 4.3 > 4.15;
  const eye = asleep ? ASLEEP.eye : level >= 4 ? 0.01 : blink ? 1 : faceFor(level).eye;
  const sway = area === "money" || area === "love" ? 1.5 : 2;
  return {
    body: `translate(${a.x.toFixed(2)} ${(62 - 60 * sy + a.y).toFixed(2)}) rotate(${(sway * Math.sin(t * 1.1 + i * 2) + a.r + 4 * droop).toFixed(2)}) scale(${sx.toFixed(4)} ${sy.toFixed(4)})`,
    look: `translate(${(3 * Math.sin(t * 0.6 + i)).toFixed(2)} ${area === "body" ? 6 : 0})`,
    eye,
    awake: !asleep && !blink && level < 4,
    shade: Math.max(0, (50 * s + a.y * 0.8) * (area === "money" ? Math.max(0.35, a.kx) : 1)),
  };
}

export const still = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Call `frame(seconds)` about 30 times a second while the page is on screen. Returns the stop function. */
export function animate(el: Element, frame: (t: number) => void): () => void {
  if (still()) {
    frame(1);
    return () => undefined;
  }
  let raf = 0;
  let last = 0;
  const step = (ms: number) => {
    raf = requestAnimationFrame(step);
    if (ms - last < 30) return;
    last = ms;
    frame(ms / 1000);
  };
  const seen = new IntersectionObserver(([entry]) => {
    cancelAnimationFrame(raf);
    if (entry.isIntersecting) raf = requestAnimationFrame(step);
  });
  seen.observe(el);
  return () => {
    seen.disconnect();
    cancelAnimationFrame(raf);
  };
}
