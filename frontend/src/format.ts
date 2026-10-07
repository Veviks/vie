/** Agorot to "₪1,200" or "₪18.50": no space, thousands comma. */
export function shekels(agorot: number): string {
  const sign = agorot < 0 ? "-" : "";
  const abs = Math.abs(agorot);
  const whole = Math.floor(abs / 100).toLocaleString("en-US");
  const cents = abs % 100;
  return `${sign}₪${whole}${cents ? "." + String(cents).padStart(2, "0") : ""}`;
}

/** Agorot to the number shown in an amount field: 1850 -> "18.50", 120000 -> "1,200". */
export function amountInput(agorot: number): string {
  const digits = agorot % 100 ? 2 : 0;
  return (agorot / 100).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function time(iso: string, timeZone: string): string {
  return new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone }).format(new Date(iso));
}

export function todayIn(timeZone: string): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone }).format(new Date());
}

/** "2026-10-03" -> "Today", "Yesterday" or "Saturday, October 3". */
export function dayLabel(isoDate: string, timeZone: string): string {
  const today = todayIn(timeZone);
  const yesterday = new Date(`${today}T12:00:00Z`);
  yesterday.setUTCDate(yesterday.getUTCDate() - 1);
  if (isoDate === today) return "Today";
  if (isoDate === yesterday.toISOString().slice(0, 10)) return "Yesterday";
  return new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric", timeZone: "UTC" }).format(
    new Date(`${isoDate}T12:00:00Z`),
  );
}

export function monthName(year: number, month: number): string {
  return new Intl.DateTimeFormat("en-US", { month: "long", timeZone: "UTC" }).format(new Date(Date.UTC(year, month - 1, 15)));
}

const shortDate = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

/** A budget month: "Oct 10 – Nov 9", or just "October" when it's a calendar month. */
export function cycleLabel(start: string, end: string): string {
  const s = new Date(`${start}T12:00:00Z`);
  const e = new Date(`${end}T12:00:00Z`);
  const next = new Date(e);
  next.setUTCDate(e.getUTCDate() + 1);
  if (s.getUTCDate() === 1 && next.getUTCDate() === 1) return monthName(s.getUTCFullYear(), s.getUTCMonth() + 1);
  return `${shortDate.format(s)} – ${shortDate.format(e)}`;
}

/** "₪120 more" / "₪120 less" / "the same". */
export function change(agorot: number): string {
  if (agorot === 0) return "the same";
  return `${shekels(Math.abs(agorot))} ${agorot > 0 ? "more" : "less"}`;
}

export function ordinal(n: number): string {
  const suffix = n % 10 === 1 && n !== 11 ? "st" : n % 10 === 2 && n !== 12 ? "nd" : n % 10 === 3 && n !== 13 ? "rd" : "th";
  return `${n}${suffix}`;
}

/** "2026-10-07" for a Date in the given timezone. */
export function isoDateIn(d: Date, timeZone: string): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone }).format(d);
}

/** Days between two "YYYY-MM-DD" dates. */
export function addDays(isoDate: string, days: number): string {
  const d = new Date(`${isoDate}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** "HH:MM" of an ISO time in the given timezone, for time inputs. */
export function hhmm(iso: string, timeZone: string): string {
  return new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone }).format(new Date(iso));
}

/** A local date + "HH:MM" in a timezone -> ISO string with the right offset. */
export function zonedIso(isoDate: string, time: string, timeZone: string): string {
  const guess = new Date(`${isoDate}T${time}:00Z`);
  const shown = new Date(guess.toLocaleString("en-US", { timeZone }));
  const asUtc = new Date(guess.toLocaleString("en-US", { timeZone: "UTC" }));
  return new Date(guess.getTime() - (shown.getTime() - asUtc.getTime())).toISOString();
}
