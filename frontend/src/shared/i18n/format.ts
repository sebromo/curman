import { useTranslation } from "react-i18next";

import type { Language } from "./index";

const LOCALES: Record<Language, string> = { es: "es-CO", en: "en-US" };
export const INSTITUTIONAL_TIME_ZONE = "America/Bogota";
export const DEFAULT_CURRENCY = "COP";

export function localeFor(language: string): string {
  return language.startsWith("en") ? LOCALES.en : LOCALES.es;
}

export interface Formatters {
  date: (value: Date | string | number) => string;
  /** A calendar date without time ("YYYY-MM-DD"), shown as that same day in every time zone. */
  day: (isoDate: string) => string;
  dateTime: (value: Date | string | number) => string;
  number: (value: number, options?: Intl.NumberFormatOptions) => string;
  percent: (fraction: number, fractionDigits?: number) => string;
  currency: (value: number, currency?: string) => string;
}

export function createFormatters(language: string): Formatters {
  const locale = localeFor(language);
  const timeZone = INSTITUTIONAL_TIME_ZONE;
  return {
    date: (value) =>
      new Intl.DateTimeFormat(locale, { dateStyle: "long", timeZone }).format(new Date(value)),
    day: (isoDate) =>
      new Intl.DateTimeFormat(locale, { dateStyle: "long", timeZone: "UTC" }).format(
        new Date(`${isoDate.slice(0, 10)}T00:00:00Z`),
      ),
    dateTime: (value) =>
      new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone }).format(
        new Date(value),
      ),
    number: (value, options) => new Intl.NumberFormat(locale, options).format(value),
    percent: (fraction, fractionDigits = 1) =>
      new Intl.NumberFormat(locale, {
        style: "percent",
        minimumFractionDigits: fractionDigits,
        maximumFractionDigits: fractionDigits,
      }).format(fraction),
    currency: (value, currency = DEFAULT_CURRENCY) =>
      new Intl.NumberFormat(locale, {
        style: "currency",
        currency,
        maximumFractionDigits: 0,
      }).format(value),
  };
}

export function useFormatters(): Formatters {
  const { i18n } = useTranslation();
  return createFormatters(i18n.language);
}
