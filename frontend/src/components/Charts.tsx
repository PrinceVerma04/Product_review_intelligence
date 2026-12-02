import { useI18n } from '../i18n';
import { formatNumber, formatPercent } from '../lib/format';
import type { CommunityCounts } from '../types/api';
import { SentimentGlyph } from './Badges';

/** Segment order keeps positive and negative at the two ends with mixed/neutral in between. */
const SEGMENTS = ['positive', 'mixed', 'neutral', 'negative'] as const;
type Segment = (typeof SEGMENTS)[number];

/** Gap between stacked segments, in percent of the bar width. */
const GAP = 1.2;

/**
 * Community sentiment counts as a small stacked bar plus the numbers as text, so the meaning
 * never depends on colour. Hovering a segment shows its count (SVG <title>).
 */
export function StackedSentimentBar({ counts }: { counts: Pick<CommunityCounts, Segment> }) {
  const { t, code, locale } = useI18n();
  const values = SEGMENTS.map((s) => ({ key: s, n: Math.max(0, counts[s] ?? 0) }));
  const total = values.reduce((sum, v) => sum + v.n, 0);
  if (total === 0) return <span className="muted small">{t('aspects.noComments')}</span>;

  const visible = values.filter((v) => v.n > 0);
  const gapTotal = GAP * (visible.length - 1);
  let x = 0;
  const rects = visible.map((v) => {
    const width = (v.n / total) * (100 - gapTotal);
    const rect = { ...v, x, width };
    x += width + GAP;
    return rect;
  });

  const label = t('aspects.counts', {
    pos: counts.positive ?? 0,
    mixed: counts.mixed ?? 0,
    neu: counts.neutral ?? 0,
    neg: counts.negative ?? 0,
  });

  return (
    <div className="sbar">
      <svg className="sbar-svg" width="100%" height="10" role="img" aria-label={label}>
        {rects.map((r) => (
          <rect key={r.key} className={`seg seg--${r.key}`} x={`${r.x}%`} y="0" width={`${r.width}%`} height="10" rx="3">
            <title>{`${formatNumber(r.n, locale)} ${code('sentiment', r.key).toLowerCase()}`}</title>
          </rect>
        ))}
      </svg>
      <span className="sbar-nums" aria-hidden="true">
        {values.map((v) => (
          <span key={v.key} className={v.n === 0 ? 'sbar-num sbar-num--zero' : 'sbar-num'}>
            <SentimentGlyph value={v.key} />
            {formatNumber(v.n, locale)}
          </span>
        ))}
      </span>
    </div>
  );
}

/** Legend for the stacked bars (identity is also carried by the glyphs). */
export function SentimentLegend() {
  const { t, code } = useI18n();
  return (
    <ul className="legend" aria-label={t('aspects.legend')}>
      {SEGMENTS.map((s) => (
        <li key={s} className="legend-item">
          <span className={`legend-swatch seg--${s}`} aria-hidden="true" />
          <SentimentGlyph value={s} />
          <span>{code('sentiment', s)}</span>
        </li>
      ))}
    </ul>
  );
}

/** Horizontal bars of comment counts per detected language. Single series, values labelled. */
export function LanguageChart({ languages }: { languages: Record<string, number> | null | undefined }) {
  const { t, code, locale } = useI18n();
  const entries = Object.entries(languages ?? {})
    .filter(([, n]) => n > 0)
    .sort((a, b) => b[1] - a[1]);
  const total = entries.reduce((sum, [, n]) => sum + n, 0);
  const max = entries[0]?.[1] ?? 0;

  return (
    <figure className="lang-chart">
      <figcaption className="lang-chart-title">{t('stats.languages')}</figcaption>
      {entries.length === 0 ? (
        <p className="muted small">{t('stats.languagesNone')}</p>
      ) : (
        <ul className="lang-rows">
          {entries.map(([lang, n]) => {
            const name = code('lang', lang, lang.toUpperCase());
            const pct = formatPercent(total ? n / total : 0, locale);
            return (
              <li key={lang} className="lang-row">
                <span className="lang-name">{name}</span>
                <svg className="lang-bar" width="100%" height="10" aria-hidden="true">
                  <rect className="lang-bar-track" x="0" y="0" width="100%" height="10" rx="3" />
                  <rect className="lang-bar-fill" x="0" y="0" width={`${max ? (n / max) * 100 : 0}%`} height="10" rx="3">
                    <title>{`${name}: ${formatNumber(n, locale)} (${pct})`}</title>
                  </rect>
                </svg>
                <span className="lang-val">{t('stats.share', { n: formatNumber(n, locale), pct })}</span>
              </li>
            );
          })}
        </ul>
      )}
    </figure>
  );
}
