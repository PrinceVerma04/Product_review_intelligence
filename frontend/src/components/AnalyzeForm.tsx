import { useId, useRef, useState, type FormEvent } from 'react';
import { useI18n, type MessageKey } from '../i18n';
import { DEFAULT_MAX_URL_LENGTH, extractVideoId } from '../lib/format';
import { OUTPUT_LANGUAGES, type AnalyzeRequest, type OutputLanguage, type PublicConfig, type SampleVideo } from '../types/api';
import { Icon } from './Icon';

interface Props {
  url: string;
  language: OutputLanguage;
  onUrlChange: (url: string) => void;
  onLanguageChange: (language: OutputLanguage) => void;
  onAnalyze: (request: AnalyzeRequest) => void;
  config: PublicConfig | null;
  samples: SampleVideo[];
  busy: boolean;
}

export function AnalyzeForm({ url, language, onUrlChange, onLanguageChange, onAnalyze, config, samples, busy }: Props) {
  const { t, code } = useI18n();
  const [productHint, setProductHint] = useState('');
  const [refresh, setRefresh] = useState(false);
  const [errorKey, setErrorKey] = useState<MessageKey | null>(null);
  const urlRef = useRef<HTMLInputElement>(null);
  const ids = {
    url: useId(),
    urlHelp: useId(),
    urlError: useId(),
    lang: useId(),
    hint: useId(),
    hintHelp: useId(),
    samples: useId(),
  };
  const maxLength = config?.max_url_length ?? DEFAULT_MAX_URL_LENGTH;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const trimmed = url.trim();
    if (!trimmed) {
      setErrorKey('form.url.required');
      urlRef.current?.focus();
      return;
    }
    if (!extractVideoId(trimmed, maxLength)) {
      setErrorKey('form.url.invalid');
      urlRef.current?.focus();
      return;
    }
    setErrorKey(null);
    const hint = productHint.trim();
    onAnalyze({ url: trimmed, language, refresh, ...(hint ? { product_hint: hint } : {}) });
  };

  const runSample = (sample: SampleVideo) => {
    setErrorKey(null);
    onUrlChange(sample.video_id);
    onAnalyze({ url: sample.video_id, language, refresh });
  };

  const describedBy = [ids.urlHelp, errorKey ? ids.urlError : null].filter(Boolean).join(' ');

  return (
    <section className="card analyze" aria-labelledby="sec-analyze">
      <h2 id="sec-analyze" className="section-title">
        {t('form.heading')}
      </h2>
      {config && !config.youtube_configured && (
        <p className="banner banner--info">
          <Icon name="info" size={16} /> {t('form.noYoutubeKey')}
        </p>
      )}
      <form className="analyze-form" onSubmit={submit} noValidate>
        <div className="analyze-row">
          <div className="field grow">
            <label htmlFor={ids.url}>{t('form.url.label')}</label>
            <input
              ref={urlRef}
              id={ids.url}
              name="url"
              type="text"
              inputMode="url"
              autoComplete="off"
              spellCheck={false}
              placeholder={t('form.url.placeholder')}
              value={url}
              maxLength={maxLength}
              aria-invalid={errorKey ? true : undefined}
              aria-describedby={describedBy}
              onChange={(e) => {
                onUrlChange(e.target.value);
                if (errorKey) setErrorKey(null);
              }}
            />
            <p id={ids.urlHelp} className="help">
              {t('form.url.help')}
            </p>
            {errorKey && (
              <p id={ids.urlError} className="field-error" role="alert">
                <Icon name="alert" size={14} /> {t(errorKey)}
              </p>
            )}
          </div>
          <div className="field">
            <label htmlFor={ids.lang}>{t('form.language.label')}</label>
            <select id={ids.lang} value={language} onChange={(e) => onLanguageChange(e.target.value as OutputLanguage)}>
              {OUTPUT_LANGUAGES.map((l) => (
                <option key={l} value={l}>
                  {code('outputLang', l)}
                </option>
              ))}
            </select>
          </div>
          <div className="field field--submit">
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? <Icon name="spinner" /> : null}
              {busy ? t('form.submitting') : t('form.submit')}
            </button>
          </div>
        </div>

        <details className="advanced">
          <summary>{t('form.advanced')}</summary>
          <div className="advanced-body">
            <div className="field">
              <label htmlFor={ids.hint}>{t('form.productHint.label')}</label>
              <input
                id={ids.hint}
                type="text"
                value={productHint}
                maxLength={160}
                aria-describedby={ids.hintHelp}
                onChange={(e) => setProductHint(e.target.value)}
              />
              <p id={ids.hintHelp} className="help">
                {t('form.productHint.help')}
              </p>
            </div>
            <label className="check">
              <input type="checkbox" checked={refresh} onChange={(e) => setRefresh(e.target.checked)} />
              <span>{t('form.refresh')}</span>
            </label>
          </div>
        </details>
      </form>

      {samples.length > 0 && (
        <div className="samples">
          <h3 id={ids.samples} className="sub-title">
            {t('form.samples.heading')}
          </h3>
          <ul className="sample-list" aria-labelledby={ids.samples}>
            {samples.map((s) => (
              <li key={s.video_id}>
                <button type="button" className="sample-chip" disabled={busy} onClick={() => runSample(s)}>
                  <span className="sample-title">{s.title}</span>
                  <span className="sample-meta">
                    <span>{s.channel}</span>
                    {s.synthetic !== false && <span className="badge badge--tag badge--tone-info">{t('form.samples.badge')}</span>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
