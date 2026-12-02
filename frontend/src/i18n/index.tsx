import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { humanize } from '../lib/format';
import { en, type Dictionary, type MessageKey } from './en';
import { hi } from './hi';

export type UiLanguage = 'en' | 'hi';
export type { MessageKey } from './en';

const DICTIONARIES: Record<UiLanguage, Dictionary> = { en, hi };
const LOCALES: Record<UiLanguage, string> = { en: 'en-IN', hi: 'hi-IN' };
const STORAGE_KEY = 'pri.uiLanguage';

/** Prefixes of message keys that localise API codes (`sentiment.positive`, `stage.fetch_comments`, …). */
export type CodeGroup =
  | 'sentiment'
  | 'confidence'
  | 'agreement'
  | 'source'
  | 'sourceType'
  | 'stage'
  | 'stageState'
  | 'lang'
  | 'category'
  | 'side'
  | 'conflict.type'
  | 'gen.method'
  | 'outputLang';

export type Vars = Record<string, string | number>;

export interface I18n {
  lang: UiLanguage;
  locale: string;
  setLang: (lang: UiLanguage) => void;
  /** Translate a UI string, replacing `{name}` placeholders. */
  t: (key: MessageKey, vars?: Vars) => string;
  /** Plural-aware translation for keys that have `_one` / `_other` variants. */
  tn: (base: string, n: number, vars?: Vars) => string;
  /** Localise an API code; unknown codes fall back to `fallback` or a humanised code. */
  code: (group: CodeGroup, value: string | null | undefined, fallback?: string) => string;
}

function interpolate(template: string, vars?: Vars): string {
  if (!vars) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : match,
  );
}

function readStoredLanguage(): UiLanguage | null {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return value === 'en' || value === 'hi' ? value : null;
  } catch {
    return null;
  }
}

function storeLanguage(lang: UiLanguage): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    /* storage unavailable (private mode): the toggle still works for this page view */
  }
}

function detectLanguage(): UiLanguage {
  const stored = readStoredLanguage();
  if (stored) return stored;
  const nav = typeof navigator !== 'undefined' ? navigator.language : '';
  return nav.toLowerCase().startsWith('hi') ? 'hi' : 'en';
}

export function createI18n(lang: UiLanguage, setLang: (lang: UiLanguage) => void): I18n {
  const dict = DICTIONARIES[lang] as Record<string, string>;
  const locale = LOCALES[lang];
  const plural = new Intl.PluralRules(locale);
  const t = (key: MessageKey, vars?: Vars) => interpolate(dict[key] ?? en[key] ?? key, vars);
  const tn = (base: string, n: number, vars?: Vars) => {
    const rule = plural.select(n);
    const template = dict[`${base}_${rule}`] ?? dict[`${base}_other`] ?? base;
    return interpolate(template, { n: new Intl.NumberFormat(locale).format(n), ...vars });
  };
  const code = (group: CodeGroup, value: string | null | undefined, fallback?: string) => {
    if (value === null || value === undefined || value === '') return fallback ?? '';
    const hit = dict[`${group}.${value}`];
    if (hit !== undefined) return hit;
    return fallback ?? humanize(value);
  };
  return { lang, locale, setLang, t, tn, code };
}

const I18nContext = createContext<I18n | null>(null);

export function I18nProvider({ children, initialLang }: { children: ReactNode; initialLang?: UiLanguage }) {
  const [lang, setLangState] = useState<UiLanguage>(() => initialLang ?? detectLanguage());

  const setLang = useCallback((next: UiLanguage) => {
    setLangState(next);
    storeLanguage(next);
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const value = useMemo(() => createI18n(lang, setLang), [lang, setLang]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18n {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error('useI18n must be used inside <I18nProvider>');
  return ctx;
}
