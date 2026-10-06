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
