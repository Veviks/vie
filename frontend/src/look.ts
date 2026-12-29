import { useEffect, useSyncExternalStore } from "react";

/** What the screen is dressed for: the hour on Home, or its own color on Money and Body. */
export type Look = "morning" | "afternoon" | "evening" | "night" | "money" | "body";

export const lookAt = (hour: number): Look => (hour < 5 || hour >= 21 ? "night" : hour < 11 ? "morning" : hour < 17 ? "afternoon" : "evening");

export function useLook(look: Look): void {
  useEffect(() => {
    document.documentElement.setAttribute("data-look", look);
    paintStatusBar();
    return () => {
      document.documentElement.removeAttribute("data-look");
      paintStatusBar();
    };
  }, [look]);
}

/** The phone's status bar takes the screen's own background. */
export function paintStatusBar(): void {
  const background = getComputedStyle(document.documentElement).getPropertyValue("--background").trim();
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", background);
}

/** The hour of the day in a timezone, with minutes: 18.5 is half past six. */
export function hourIn(timeZone: string, date = new Date()): number {
  const [h, m] = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone }).format(date).split(":").map(Number);
  return h + m / 60;
}

const everyMinute = (notify: () => void) => {
  const timer = setInterval(notify, 30_000);
  document.addEventListener("visibilitychange", notify);
  return () => {
    clearInterval(timer);
    document.removeEventListener("visibilitychange", notify);
  };
};

/** The hour right now, kept up to date while the screen is open. */
export const useHour = (timeZone: string): number => useSyncExternalStore(everyMinute, () => hourIn(timeZone));
