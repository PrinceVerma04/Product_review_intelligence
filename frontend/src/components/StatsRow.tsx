import { useI18n, type MessageKey } from '../i18n';
import { formatNumber } from '../lib/format';
import type { Statistics } from '../types/api';
import { LanguageChart } from './Charts';
import { Icon } from './Icon';

const TILES: { key: keyof Statistics; label: MessageKey }[] = [
  { key: 'comments_fetched', label: 'stats.analysed' },
  { key: 'relevant_comments', label: 'stats.relevant' },
  { key: 'spam_filtered', label: 'stats.spam' },
  { key: 'duplicates', label: 'stats.duplicates' },
  { key: 'injection_flagged', label: 'stats.injection' },
];

export function StatsRow({ stats }: { stats: Statistics }) {
  const { t, code, locale } = useI18n();
  const transcriptOk = stats.transcript_available === true;

  return (
    <section className="card" aria-labelledby="sec-stats">
      <h2 id="sec-stats" className="section-title">
        {t('section.stats')}
      </h2>
      <div className="stats-layout">
        <dl className="stat-tiles">
          {TILES.map((tile) => (
            <div key={tile.key} className="stat-tile">
              <dt>{t(tile.label)}</dt>
              <dd>{formatNumber(stats[tile.key] as number | null, locale)}</dd>
            </div>
          ))}
          <div className={`stat-tile ${transcriptOk ? '' : 'stat-tile--warn'}`}>
            <dt>{t('stats.transcript')}</dt>
            <dd className="stat-text">
              {transcriptOk ? (
                <>
                  <Icon name="check" size={16} /> {t('stats.transcriptAvailable')}
                  {stats.transcript_language && (
                    <span className="muted small"> · {code('lang', stats.transcript_language)}</span>
                  )}
                  {stats.transcript_auto_generated && (
                    <span className="muted small"> · {t('stats.autoCaptions')}</span>
                  )}
                </>
              ) : (
                <>
                  <Icon name="alert" size={16} /> {t('stats.transcriptUnavailable')}
                </>
              )}
            </dd>
          </div>
        </dl>
        <LanguageChart languages={stats.languages} />
      </div>
    </section>
  );
}
