import { useEffect, useState } from 'react';
import { useI18n } from '../i18n';
import { htmlLang } from '../lib/format';
import type { Evidence } from '../types/api';
import { LanguageBadge, Tag } from './Badges';
import { AspectTags, ClaimedExperienceBadge, LikeCount } from './EvidenceCard';
import { useEvidence } from './evidenceContext';
import { ExternalLink } from './ExternalLink';
import { Icon } from './Icon';
import { Section } from './ReportSections';

/** A comment with an original / translation toggle when a translation exists. */
export function CommentCard({ evidence }: { evidence: Evidence }) {
  const { t } = useI18n();
  const [showOriginal, setShowOriginal] = useState(false);
  const flags = evidence.flags ?? {};
  const hasTranslation = Boolean(evidence.translated_text);
  const showingTranslation = hasTranslation && !showOriginal;

  return (
    <article className="comment-card" aria-label={evidence.key}>
      <div className="comment-meta-top">
        <LikeCount n={evidence.like_count} />
        <LanguageBadge language={evidence.language} />
        {flags.claimed_experience && <ClaimedExperienceBadge days={flags.usage_days} />}
        {flags.is_reply && (
          <Tag>
            <Icon name="reply" size={12} /> {t('comment.reply')}
          </Tag>
        )}
        <span className="evidence-key">{evidence.key}</span>
      </div>
      {showingTranslation && <p className="evidence-label">{t('comment.translation')}</p>}
      <blockquote className="comment-text" lang={showingTranslation ? undefined : htmlLang(evidence.language)}>
        {showingTranslation ? evidence.translated_text : evidence.text}
      </blockquote>
      <AspectTags aspects={evidence.aspects ?? []} />
      <div className="comment-actions">
        {hasTranslation && (
          <button
            type="button"
            className="btn btn-quiet btn-sm"
            aria-pressed={showOriginal}
            onClick={() => setShowOriginal((v) => !v)}
          >
            {showOriginal ? t('comment.showTranslation') : t('comment.showOriginal')}
          </button>
        )}
        <ExternalLink href={evidence.url}>{t('comment.viewOnYouTube')}</ExternalLink>
      </div>
    </article>
  );
}

export function UsefulComments({ ids }: { ids: string[] }) {
  const { t } = useI18n();
  const { lookup, ensure, isPending } = useEvidence();

  useEffect(() => {
    ensure(ids);
  }, [ids, ensure]);

  return (
    <Section id="sec-useful" title={t('section.useful')}>
      {ids.length === 0 ? (
        <p className="empty">{t('empty.useful')}</p>
      ) : (
        <ol className="card-grid comment-grid">
          {ids.map((id) => {
            const evidence = lookup(id);
            return (
              <li key={id}>
                {evidence ? (
                  <CommentCard evidence={evidence} />
                ) : (
                  <p className="evidence-missing">
                    {isPending(id) ? t('drawer.loading') : t('drawer.missing', { id })}
                  </p>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </Section>
  );
}
