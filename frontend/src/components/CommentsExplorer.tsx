import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { useI18n } from '../i18n';
import { api, isAbortError } from '../lib/api';
import { formatDays, htmlLang } from '../lib/format';
import type { CommentItem, CommentSort, Report } from '../types/api';
import { LanguageBadge, SentimentBadge, Tag } from './Badges';
import { ClaimedExperienceBadge, LikeCount } from './EvidenceCard';
import { ExternalLink } from './ExternalLink';
import { Icon } from './Icon';
import { describeError } from './errors';

const PAGE_SIZE = 20;
const SENTIMENTS = ['positive', 'negative', 'mixed', 'neutral'] as const;
const SORTS: CommentSort[] = ['score', 'likes', 'recent'];

interface Props {
  report: Report;
  analysisId: string;
}

/** Optional "All comments" explorer backed by `GET /videos/{id}/comments`. */
export function CommentsExplorer({ report, analysisId }: Props) {
  const i18n = useI18n();
  const { t, tn } = i18n;
  const [open, setOpen] = useState(false);
  const [aspect, setAspect] = useState('');
  const [sentiment, setSentiment] = useState('');
  const [sort, setSort] = useState<CommentSort>('score');
  const [items, setItems] = useState<CommentItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const controller = useRef<AbortController | null>(null);
  const ids = { aspect: useId(), sentiment: useId(), sort: useId() };

  const aspects = useMemo(() => {
    const seen = new Map<string, string>();
    for (const row of report.aspects) if (!seen.has(row.aspect)) seen.set(row.aspect, row.display);
    return Array.from(seen.entries());
  }, [report]);

  const load = (offset: number) => {
    controller.current?.abort();
    const ctrl = new AbortController();
    controller.current = ctrl;
    setLoading(true);
    setError(null);
    api
      .comments(
        report.video.id,
        { aspect: aspect || undefined, sentiment: sentiment || undefined, sort, limit: PAGE_SIZE, offset, analysisId },
        ctrl.signal,
      )
      .then((page) => {
        setTotal(page.total);
        setItems((prev) => (offset === 0 ? page.items : [...prev, ...page.items]));
      })
      .catch((err: unknown) => {
        if (!isAbortError(err)) setError(err);
      })
      .finally(() => {
        if (controller.current === ctrl) setLoading(false);
      });
  };

  useEffect(() => {
    if (open) load(0);
    // Reload from the first page whenever a filter changes while the explorer is open.
  }, [open, aspect, sentiment, sort]);

  useEffect(() => () => controller.current?.abort(), []);

  return (
    <details className="card explorer" onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}>
      <summary className="explorer-summary">{t('explorer.toggle')}</summary>
      {open && (
        <div className="explorer-body">
          <div className="filters">
            <div className="field">
              <label htmlFor={ids.aspect}>{t('explorer.aspect')}</label>
              <select id={ids.aspect} value={aspect} onChange={(e) => setAspect(e.target.value)}>
                <option value="">{t('explorer.anyAspect')}</option>
                {aspects.map(([code, display]) => (
                  <option key={code} value={code}>
                    {display}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor={ids.sentiment}>{t('explorer.sentiment')}</label>
              <select id={ids.sentiment} value={sentiment} onChange={(e) => setSentiment(e.target.value)}>
                <option value="">{t('explorer.anySentiment')}</option>
                {SENTIMENTS.map((s) => (
                  <option key={s} value={s}>
                    {i18n.code('sentiment', s)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor={ids.sort}>{t('explorer.sort')}</label>
              <select id={ids.sort} value={sort} onChange={(e) => setSort(e.target.value as CommentSort)}>
                {SORTS.map((s) => (
                  <option key={s} value={s}>
                    {t(`explorer.sort.${s}`)}
                  </option>
                ))}
              </select>
            </div>
          </div>
          {sentiment && !aspect && <p className="muted small">{t('explorer.sentimentNeedsAspect')}</p>}

          <p className="muted small" role="status">
            {loading && items.length === 0 ? t('common.loading') : tn('explorer.total', total)}
          </p>
          {error !== null && (
            <p className="banner banner--error" role="alert">
              <Icon name="alert" /> {describeError(error, i18n)}
            </p>
          )}
          {!loading && error === null && items.length === 0 && <p className="empty">{t('explorer.none')}</p>}

          <ul className="explorer-list">
            {items.map((c) => (
              <li key={c.comment_id} className="comment-card">
                <div className="comment-meta-top">
                  <LikeCount n={c.like_count} />
                  <LanguageBadge language={c.language} />
                  {c.overall_sentiment && <SentimentBadge value={c.overall_sentiment} size="sm" />}
                  {c.experience?.startsWith('claimed') && (
                    <ClaimedExperienceBadge days={c.usage_duration_days ? formatDays(c.usage_duration_days) : null} />
                  )}
                  {c.is_reply && <Tag>{t('comment.reply')}</Tag>}
                  {c.evidence_key && <span className="evidence-key">{c.evidence_key}</span>}
                </div>
                <blockquote className="comment-text" lang={htmlLang(c.language)}>
                  {c.text}
                </blockquote>
                <div className="comment-actions">
                  <ExternalLink href={c.url}>{t('comment.viewOnYouTube')}</ExternalLink>
                </div>
              </li>
            ))}
          </ul>
          {items.length < total && (
            <button type="button" className="btn btn-secondary" disabled={loading} onClick={() => load(items.length)}>
              {loading ? t('common.loading') : t('explorer.loadMore')}
            </button>
          )}
        </div>
      )}
    </details>
  );
}
