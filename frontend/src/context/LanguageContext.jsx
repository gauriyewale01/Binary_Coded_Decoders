import { createContext, useCallback, useContext, useMemo, useState } from 'react';
import { TRANSLATIONS } from '@/i18n/translations';

const LanguageContext = createContext(null);

const initialLang = () => {
  const saved = localStorage.getItem('aegis.lang');
  if (saved && TRANSLATIONS[saved]) return saved;
  return 'en';
};

export function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(initialLang);

  const setLang = useCallback((code) => {
    const next = TRANSLATIONS[code] ? code : 'en';
    setLangState(next);
    localStorage.setItem('aegis.lang', next);
  }, []);

  const cycleLang = useCallback(() => {
    setLangState((prev) => {
      const next = prev === 'en' ? 'hi' : prev === 'hi' ? 'mr' : 'en';
      localStorage.setItem('aegis.lang', next);
      return next;
    });
  }, []);

  const t = useCallback((key) => {
    return TRANSLATIONS[lang]?.[key] || TRANSLATIONS.en[key] || key;
  }, [lang]);

  const value = useMemo(() => ({ lang, setLang, cycleLang, t }), [lang, setLang, cycleLang, t]);

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export const useLanguage = () => {
  const ctx = useContext(LanguageContext);
  if (!ctx) {
    return { lang: 'en', setLang: () => {}, cycleLang: () => {}, t: (k) => TRANSLATIONS.en[k] || k };
  }
  return ctx;
};
