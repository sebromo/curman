import i18n from "i18next";
import LanguageDetector from "i18next-browser-languagedetector";
import { initReactI18next } from "react-i18next";

import enOrganization from "@/locales/en/organization.json";
import enEvidence from "@/locales/en/evidence.json";
import enEvaluation from "@/locales/en/evaluation.json";
import enCurriculum from "@/locales/en/curriculum.json";
import enImprovement from "@/locales/en/improvement.json";
import enAdministration from "@/locales/en/administration.json";
import enRegulatory from "@/locales/en/regulatory.json";
import enQuality from "@/locales/en/quality.json";
import enIndicators from "@/locales/en/indicators.json";
import enOutcomes from "@/locales/en/outcomes.json";
import esOrganization from "@/locales/es/organization.json";
import esEvidence from "@/locales/es/evidence.json";
import esEvaluation from "@/locales/es/evaluation.json";
import esCurriculum from "@/locales/es/curriculum.json";
import esImprovement from "@/locales/es/improvement.json";
import esAdministration from "@/locales/es/administration.json";
import esRegulatory from "@/locales/es/regulatory.json";
import esQuality from "@/locales/es/quality.json";
import esIndicators from "@/locales/es/indicators.json";
import esOutcomes from "@/locales/es/outcomes.json";
import enWorkspace from "@/locales/en/workspace.json";
import esWorkspace from "@/locales/es/workspace.json";
import enNotifications from "@/locales/en/notifications.json";
import esNotifications from "@/locales/es/notifications.json";
import enGovernance from "@/locales/en/governance.json";
import esGovernance from "@/locales/es/governance.json";
import enEvidenceRequests from "@/locales/en/evidenceRequests.json";
import esEvidenceRequests from "@/locales/es/evidenceRequests.json";
import enSurveys from "@/locales/en/surveys.json";
import esSurveys from "@/locales/es/surveys.json";
import enMasterTables from "@/locales/en/masterTables.json";
import esMasterTables from "@/locales/es/masterTables.json";
import enQualityWork from "@/locales/en/qualityWork.json";
import esQualityWork from "@/locales/es/qualityWork.json";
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
  es: {
    common: esCommon,
    identity: esIdentity,
    home: esHome,
    organization: esOrganization,
    evidence: esEvidence,
    evaluation: esEvaluation,
    curriculum: esCurriculum,
    improvement: esImprovement,
    administration: esAdministration,
    regulatory: esRegulatory,
    quality: esQuality,
    indicators: esIndicators,
    outcomes: esOutcomes,
    workspace: esWorkspace,
    notifications: esNotifications,
    governance: esGovernance,
    evidenceRequests: esEvidenceRequests,
    surveys: esSurveys,
    masterTables: esMasterTables,
    qualityWork: esQualityWork,
  },
  en: {
    common: enCommon,
    identity: enIdentity,
    home: enHome,
    organization: enOrganization,
    evidence: enEvidence,
    evaluation: enEvaluation,
    curriculum: enCurriculum,
    improvement: enImprovement,
    administration: enAdministration,
    regulatory: enRegulatory,
    quality: enQuality,
    indicators: enIndicators,
    outcomes: enOutcomes,
    workspace: enWorkspace,
    notifications: enNotifications,
    governance: enGovernance,
    evidenceRequests: enEvidenceRequests,
    surveys: enSurveys,
    masterTables: enMasterTables,
    qualityWork: enQualityWork,
  },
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
