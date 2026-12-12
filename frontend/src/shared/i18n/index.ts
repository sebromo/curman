import i18n from "i18next";
import LanguageDetector from "i18next-browser-languagedetector";
import { initReactI18next } from "react-i18next";

import enCommon from "@/locales/en/common.json";
import enHome from "@/locales/en/home.json";
import enIdentity from "@/locales/en/identity.json";
import esCommon from "@/locales/es/common.json";
import esHome from "@/locales/es/home.json";
import esIdentity from "@/locales/es/identity.json";

export const SUPPORTED_LANGUAGES = ["es", "en"] as const;
export type Language = (typeof SUPPORTED_LANGUAGES)[number];
export const DEFAULT_LANGUAGE: Language = "es";
export const LANGUAGE_STORAGE_KEY = "curman.language";

// One namespace per functional module; add new modules' files here.
export const resources = {
  es: { common: esCommon, identity: esIdentity, home: esHome },
  en: { common: enCommon, identity: enIdentity, home: enHome },
} as const;

export function isSupportedLanguage(value: unknown): value is Language {
  return SUPPORTED_LANGUAGES.some((language) => language === value);
}

void i18n
  .use(LanguageDetector)
  .use(initReactI18next)
  .init({
    resources,
    fallbackLng: DEFAULT_LANGUAGE,
    supportedLngs: SUPPORTED_LANGUAGES,
    load: "languageOnly",
    defaultNS: "common",
    ns: Object.keys(resources.es),
    interpolation: { escapeValue: false },
    // The browser language is deliberately ignored: new users always start in Spanish.
    detection: {
      order: ["localStorage"],
      lookupLocalStorage: LANGUAGE_STORAGE_KEY,
      caches: ["localStorage"],
    },
  });

function syncDocumentLanguage(language: string): void {
  document.documentElement.lang = language;
}
syncDocumentLanguage(i18n.language);
i18n.on("languageChanged", syncDocumentLanguage);

export default i18n;
