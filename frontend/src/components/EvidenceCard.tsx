import { useI18n } from '../i18n';
import { formatDays, formatTimestamp, htmlLang } from '../lib/format';
import type { Evidence } from '../types/api';
import { LanguageBadge, SentimentGlyph, SourceBadge, Tag } from './Badges';
import { useEvidence } from './evidenceContext';
import { ExternalLink } from './ExternalLink';
import { Icon } from './Icon';

export function ClaimedExperienceBadge({ days }: { days: number | null | undefined }) {
  const { t, tn } = useI18n();
  const label = days ? tn('comment.claimedDays', formatDays(days)) : t('comment.claimed');
  return (
    <span className="badge badge--claimed" title={t('comment.claimedNote')}>
      <Icon name="clock" size={13} />
      <span>{label}</span>
      <span className="sr-only"> ({t('comment.claimedNote')})</span>
    </span>
  );
}

export function LikeCount({ n }: { n: number | null | undefined }) {
  const { tn } = useI18n();
  if (n === null || n === undefined) return null;
  return (
    <span className="meta-item">
      <Icon name="thumb" size={13} />
      <span>{tn('comment.likes', n)}</span>
    </span>
  );
}

export function AspectTags({ aspects }: { aspects: { aspect: string; sentiment: string }[] }) {
  const { code, t } = useI18n();
  const { aspectLabel } = useEvidence();
  if (aspects.length === 0) return null;
  return (
    <ul className="aspect-tags" aria-label={t('evidence.aspects')}>
      {aspects.map((a) => (
        <li key={`${a.aspect}-${a.sentiment}`} className={`aspect-tag aspect-tag--${a.sentiment}`}>
          <SentimentGlyph value={a.sentiment} />
          <span>
            {aspectLabel(a.aspect)}
            <span className="aspect-tag-sent">: {code('sentiment', a.sentiment)}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** One evidence item as shown in the evidence drawer. */
export function EvidenceCard({ evidence }: { evidence: Evidence }) {
  const { t, tn } = useI18n();
  const e = evidence;
  const flags = e.flags ?? {};
  const time = e.timestamp ?? (e.start_time !== null ? formatTimestamp(e.start_time) : null);

  return (
    <article className={`evidence-card evidence-card--${e.source}`} aria-label={`${e.key}`}>
      <header className="evidence-head">
        <SourceBadge source={e.source} />
        <span className="evidence-key">{e.key}</span>
        <LanguageBadge language={e.language} />
        {e.source === 'transcript' && time && (
          <ExternalLink href={e.url} icon="play" className="timestamp-link">
            {t('evidence.watchAt', { time })}
          </ExternalLink>
        )}
      </header>

      {e.translated_text ? (
        <div className="evidence-texts">
          <p className="evidence-label">{t('comment.original')}</p>
          <blockquote className="evidence-text" lang={htmlLang(e.language)}>
            {e.text}
          </blockquote>
          <p className="evidence-label">{t('comment.translation')}</p>
          <blockquote className="evidence-text evidence-text--translation">{e.translated_text}</blockquote>
        </div>
      ) : (
        <blockquote className="evidence-text" lang={htmlLang(e.language)}>
          {e.text}
        </blockquote>
      )}

      <div className="evidence-meta">
        {e.source === 'comment' && <LikeCount n={e.like_count} />}
        {e.source === 'comment' && e.reply_count ? (
          <span className="meta-item">
            <Icon name="comment" size={13} />
            <span>{tn('comment.replies', e.reply_count)}</span>
          </span>
        ) : null}
        {flags.claimed_experience && <ClaimedExperienceBadge days={flags.usage_days} />}
        {flags.is_reply && (
          <Tag>
            <Icon name="reply" size={12} /> {t('comment.reply')}
          </Tag>
        )}
        {flags.duplicate && <Tag>{t('comment.duplicate')}</Tag>}
        {flags.auto_generated_captions && <Tag tone="warn">{t('evidence.autoCaptions')}</Tag>}
        {flags.product_inferred && <Tag>{t('evidence.productInferred')}</Tag>}
        {e.source === 'description' && <Tag tone="info">{t('evidence.creatorPublished')}</Tag>}
        {e.source === 'comment' && (
          <ExternalLink href={e.url} className="comment-link">
            {t('evidence.viewComment')}
          </ExternalLink>
        )}
      </div>

      <AspectTags aspects={e.aspects ?? []} />
    </article>
  );
}
