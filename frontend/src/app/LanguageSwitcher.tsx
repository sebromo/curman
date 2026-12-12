import { useTranslation } from "react-i18next";

import { useAuth } from "@/features/identity/AuthContext";
import { SUPPORTED_LANGUAGES, isSupportedLanguage } from "@/shared/i18n";

export default function LanguageSwitcher() {
  const { t, i18n } = useTranslation();
  const { changeLanguage } = useAuth();
  const current = SUPPORTED_LANGUAGES.find((language) => i18n.language.startsWith(language));

  return (
    <div className="language-switcher">
      <label htmlFor="language">{t("language.label")}</label>
      <select
        id="language"
        value={current}
        onChange={(event) => {
          const next = event.target.value;
          if (isSupportedLanguage(next)) void changeLanguage(next);
        }}
      >
        {SUPPORTED_LANGUAGES.map((language) => (
          <option key={language} value={language}>
            {t(`language.${language}`)}
          </option>
        ))}
      </select>
    </div>
  );
}
