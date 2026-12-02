import { useI18n } from '../i18n';
import { summaryMarkdownUrl } from '../lib/api';
import { formatDate, formatNumber } from '../lib/format';
import type { SummaryResponse } from '../types/api';
import { Icon } from './Icon';

interface Props {
  summary: SummaryResponse;
  busy: boolean;
  onRefresh: () => void;
}

export function ReportFooter({ summary, busy, onRefresh }: Props) {
  const { t, code, locale } = useI18n();
  const { report } = summary;
  const gen = report.generation ?? { method: summary.method, provider: null, model: null };
  const providerModel = [gen.provider, gen.model].filter(Boolean).join(' / ');
  const dropped = gen.validation?.dropped_count;
  const videoId = report.video.id;

  return (
    <footer className="card report-footer" aria-labelledby="sec-generation">
      <h2 id="sec-generation" className="section-title">
        {t('section.generation')}
      </h2>
      <dl className="gen-facts">
        <div>
          <dt>{t('gen.method')}</dt>
          <dd>{code('gen.method', gen.method)}</dd>
        </div>
        <div>
          <dt>{t('gen.model')}</dt>
          <dd>{providerModel || t('gen.none')}</dd>
        </div>
        {dropped !== undefined && (
          <div>
            <dt>{t('gen.dropped')}</dt>
            <dd>{formatNumber(dropped, locale)}</dd>
          </div>
        )}
        {summary.created_at && (
          <div>
            <dt>{t('gen.generated')}</dt>
            <dd>{formatDate(summary.created_at, locale)}</dd>
          </div>
        )}
        {gen.note && (
          <div className="gen-note">
            <dt>{t('gen.note')}</dt>
            <dd>{gen.note}</dd>
          </div>
        )}
      </dl>
      <div className="footer-actions">
        <a
          className="btn btn-secondary"
          href={summaryMarkdownUrl(videoId, summary.language)}
          download={`${videoId}-${summary.language}.md`}
        >
          <Icon name="download" /> {t('gen.download')}
        </a>
        <button type="button" className="btn btn-secondary" onClick={onRefresh} disabled={busy}>
          <Icon name="refresh" /> {t('gen.refresh')}
        </button>
      </div>
    </footer>
  );
}
