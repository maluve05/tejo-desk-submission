// Number and date formatting through Intl, in the interface language (en-GB or pt-PT).
// Missing or non-numeric values show as "–", never as 0.
let locale = "en-GB";
let eur = new Intl.NumberFormat(locale, { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
let eur2 = new Intl.NumberFormat(locale, { style: "currency", currency: "EUR", maximumFractionDigits: 2 });
let dateTime = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
let shortDate = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
let clock = new Intl.DateTimeFormat(locale, { hour: "2-digit", minute: "2-digit" });

/** Called by LanguageProvider whenever the language changes. */
export function setLocale(next: string): void {
  if (next === locale) return;
  locale = next;
  eur = new Intl.NumberFormat(locale, { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
  eur2 = new Intl.NumberFormat(locale, { style: "currency", currency: "EUR", maximumFractionDigits: 2 });
  dateTime = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  shortDate = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  clock = new Intl.DateTimeFormat(locale, { hour: "2-digit", minute: "2-digit" });
}

const isNum = (n: unknown): n is number => typeof n === "number" && Number.isFinite(n);
function dateOf(iso: unknown): Date | null {
  const d = new Date(String(iso ?? ""));
  return Number.isNaN(d.getTime()) ? null : d;
}

export const fmtEur = (n: unknown) => (isNum(n) ? eur.format(n) : "–");
export const fmtPrice = (n: unknown) => (isNum(n) ? eur2.format(n) : "–");
export const fmtNumber = (n: unknown, digits = 0) =>
  isNum(n) ? n.toLocaleString(locale, { maximumFractionDigits: digits }) : "–";
export const fmtPct = (n: unknown, digits = 1) =>
  isNum(n) ? `${n.toLocaleString(locale, { minimumFractionDigits: digits, maximumFractionDigits: digits })}%` : "–";
export function fmtDateTime(iso: unknown): string {
  const d = dateOf(iso);
  return d ? dateTime.format(d) : "";
}
export function fmtShortDate(iso: unknown): string {
  const d = dateOf(iso);
  return d ? shortDate.format(d) : "";
}
export function fmtClock(iso: unknown): string {
  const d = dateOf(iso);
  return d ? clock.format(d) : "";
}
/** Seconds since 1970 (the security log), shown as a full local date and time. */
export const fmtSeconds = (n: unknown) =>
  isNum(n) ? new Date(n * 1000).toLocaleString(locale, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";
