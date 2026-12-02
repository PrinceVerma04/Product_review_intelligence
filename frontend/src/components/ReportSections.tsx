import type { ReactNode } from 'react';
import { useI18n } from '../i18n';
import { htmlLang } from '../lib/format';
import type { Claim, Cluster, Limitation, Report } from '../types/api';
import { SentimentBadge } from './Badges';
import { ClaimList } from './ClaimList';
import { EvidenceChips } from './EvidenceChips';
import { useEvidence } from './evidenceContext';
import { Icon } from './Icon';

export function Section({
  id,
  title,
  children,
  className,
}: {
  id: string;
  title: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={className ? `card ${className}` : 'card'} aria-labelledby={id}>
      <h2 id={id} className="section-title">
        {title}
      </h2>
      {children}
    </section>
  );
}

export function QuickSummary({ claims }: { claims: Claim[] }) {
  const { t } = useI18n();
  return (
    <Section id="sec-quick" title={t('section.quickSummary')} className="quick-summary">
      <ClaimList claims={claims} emptyKey="empty.quickSummary" className="claims--summary" />
    </Section>
  );
}

export function ProsCons({ pros, cons }: { pros: Claim[]; cons: Claim[] }) {
  const { t } = useI18n();
  return (
    <div className="two-col">
      <section className="card pros" aria-labelledby="sec-pros">
        <h2 id="sec-pros" className="section-title section-title--pros">
          <span className="title-glyph" aria-hidden="true">
            +
          </span>
          {t('section.pros')}
        </h2>
        <ClaimList claims={pros} emptyKey="empty.pros" showSourceType />
      </section>
      <section className="card cons" aria-labelledby="sec-cons">
        <h2 id="sec-cons" className="section-title section-title--cons">
          <span className="title-glyph" aria-hidden="true">
            −
          </span>
          {t('section.cons')}
        </h2>
        <ClaimList claims={cons} emptyKey="empty.cons" showSourceType />
      </section>
    </div>
  );
}

export function Perspectives({ reviewer, community }: { reviewer: Claim[]; community: Claim[] }) {
  const { t } = useI18n();
  return (
    <div className="two-col">
      <section className="card" aria-labelledby="sec-reviewer">
        <h2 id="sec-reviewer" className="section-title">
          <Icon name="play" size={16} /> {t('section.reviewer')}
        </h2>
        <ClaimList claims={reviewer} emptyKey="empty.reviewer" />
      </section>
      <section className="card" aria-labelledby="sec-community">
        <h2 id="sec-community" className="section-title">
          <Icon name="comment" size={16} /> {t('section.community')}
        </h2>
        <ClaimList claims={community} emptyKey="empty.community" />
      </section>
    </div>
  );
}

/** Find the opinion cluster a common-experience claim was built from (representative + aspect). */
function matchCluster(claim: Claim, clusters: Cluster[]): Cluster | undefined {
  const rep = claim.evidence_ids[0];
  if (!rep) return undefined;
  const candidates = clusters.filter((c) => c.representative_id === rep && (!claim.aspect || c.aspect === claim.aspect));
  if (candidates.length <= 1) return candidates[0];
  const ids = new Set(claim.evidence_ids);
  return candidates.find((c) => c.member_ids.every((m) => ids.has(m))) ?? candidates[0];
}

export function CommonExperiences({ report }: { report: Report }) {
  const { t, tn } = useI18n();
  const { open, aspectLabel, productName } = useEvidence();
  const lang = htmlLang(report.language);
  const claims = report.common_experiences;

  return (
    <Section id="sec-common" title={t('section.common')}>
      {claims.length === 0 ? (
        <p className="empty">{t('empty.common')}</p>
      ) : (
        <ul className="card-grid">
          {claims.map((claim, index) => {
            const cluster = matchCluster(claim, report.clusters);
            const count = cluster?.independent_count ?? claim.evidence_ids.length;
            const aspect = claim.aspect ? aspectLabel(claim.aspect) : cluster?.display;
            const product = report.products.length > 1 ? productName(cluster?.product_key) : null;
            return (
              <li key={`${index}-${claim.aspect ?? ''}`} className="mini-card">
                <div className="mini-card-head">
                  {cluster && <SentimentBadge value={cluster.sentiment} size="sm" />}
                  {aspect && (
                    <span className="mini-card-aspect" lang={lang}>
                      {aspect}
                      {product ? ` · ${product}` : ''}
                    </span>
                  )}
                </div>
                <p className="mini-card-count">{tn('common.independent', count)}</p>
                <button
                  type="button"
                  className="claim-text"
                  lang={lang}
                  onClick={() =>
                    open({
                      title: claim.text,
                      titleLang: lang,
                      groups: [{ key: 'cited', title: t('group.cited'), ids: cluster?.member_ids ?? claim.evidence_ids }],
                    })
                  }
                >
                  {claim.text}
                  <span className="sr-only"> — {t('claim.showEvidence')}</span>
                </button>
                <EvidenceChips ids={claim.evidence_ids} title={claim.text} titleLang={lang} max={4} />
              </li>
            );
          })}
        </ul>
      )}
    </Section>
  );
}

export function Limitations({ items }: { items: Limitation[] }) {
  const { t } = useI18n();
  return (
    <Section id="sec-limitations" title={t('section.limitations')}>
      {items.length === 0 ? (
        <p className="empty">{t('empty.limitations')}</p>
      ) : (
        <ul className="plain-list limitations">
          {items.map((item) => (
            <li key={`${item.code}-${item.message.slice(0, 16)}`}>
              <Icon name="info" size={14} /> <span>{item.message}</span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
