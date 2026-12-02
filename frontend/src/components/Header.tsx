import { useI18n, type UiLanguage } from '../i18n';

const OPTIONS: { value: UiLanguage; label: string; lang: string }[] = [
  { value: 'en', label: 'EN', lang: 'en' },
  { value: 'hi', label: 'हिंदी', lang: 'hi' },
];

export function Header() {
  const { t, lang, setLang } = useI18n();
  return (
    <header className="site-header">
      <div className="container header-inner">
        <div className="brand">
          <svg className="brand-mark" width="32" height="32" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
            <rect width="32" height="32" rx="7" className="brand-mark-bg" />
            <path d="M12 9.5v13l11-6.5z" className="brand-mark-fg" />
          </svg>
          <div>
            <h1 className="app-title">{t('app.title')}</h1>
            <p className="tagline">{t('app.tagline')}</p>
          </div>
        </div>
        <div className="segmented" role="group" aria-label={t('app.uiLanguage')}>
          {OPTIONS.map((o) => (
            <button
              key={o.value}
              type="button"
              lang={o.lang}
              aria-pressed={lang === o.value}
              className={lang === o.value ? 'seg-btn seg-btn--on' : 'seg-btn'}
              onClick={() => setLang(o.value)}
            >
              {o.label}
            </button>
          ))}
        </div>
      </div>
    </header>
  );
}
