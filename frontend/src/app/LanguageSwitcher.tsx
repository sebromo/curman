import { Select, SelectItem } from "@carbon/react";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/features/identity/AuthContext";
import { SUPPORTED_LANGUAGES, isSupportedLanguage } from "@/shared/i18n";

/** Interface language selector; signed-in users' choice is saved to their profile. */
export default function LanguageSwitcher() {
  const { t, i18n } = useTranslation();
  const { changeLanguage } = useAuth();
  const current = SUPPORTED_LANGUAGES.find((language) => i18n.language.startsWith(language));

  return (
    <Select
      id="language"
      size="sm"
      inline
      hideLabel
      labelText={t("language.label")}
      value={current}
      onChange={(event) => {
        const next = event.target.value;
        if (isSupportedLanguage(next)) void changeLanguage(next);
      }}
    >
      {SUPPORTED_LANGUAGES.map((language) => (
        <SelectItem key={language} value={language} text={t(`language.${language}`)} />
      ))}
    </Select>
  );
}
