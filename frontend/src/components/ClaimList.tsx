import { useI18n, type MessageKey } from '../i18n';
import { htmlLang } from '../lib/format';
import type { Claim } from '../types/api';
import { Tag } from './Badges';
import { EvidenceChips } from './EvidenceChips';
import { useEvidence } from './evidenceContext';

interface Props {
  claims: Claim[];
  emptyKey: MessageKey;
  showSourceType?: boolean;
  className?: string;
  ordered?: boolean;
}

/**
 * Report prose (already in the report language) with its citations. The claim text is a button
 * that opens every cited item in the evidence drawer; the chips open single items.
 */
export function ClaimList({ claims, emptyKey, showSourceType = false, className, ordered = false }: Props) {
  const { t, code } = useI18n();
  const { open, reportLanguage } = useEvidence();
  const lang = htmlLang(reportLanguage);

  if (claims.length === 0) return <p className="empty">{t(emptyKey)}</p>;

  const items = claims.map((claim, index) => {
    const hasEvidence = claim.evidence_ids.length > 0;
    return (
      <li key={`${index}-${claim.text.slice(0, 24)}`} className="claim">
        {hasEvidence ? (
          <button
            type="button"
            className="claim-text"
            lang={lang}
            onClick={() =>
              open({
                title: claim.text,
                titleLang: lang,
                groups: [{ key: 'cited', title: t('group.cited'), ids: claim.evidence_ids }],
              })
            }
          >
            {claim.text}
            <span className="sr-only"> — {t('claim.showEvidence')}</span>
          </button>
        ) : (
          <span className="claim-text claim-text--static" lang={lang}>
            {claim.text}
          </span>
        )}
        <span className="claim-meta">
          {showSourceType && claim.source_type && <Tag>{code('sourceType', claim.source_type)}</Tag>}
          <EvidenceChips ids={claim.evidence_ids} title={claim.text} titleLang={lang} max={4} />
        </span>
      </li>
    );
  });

  return ordered ? (
    <ol className={className ? `claims ${className}` : 'claims'}>{items}</ol>
  ) : (
    <ul className={className ? `claims ${className}` : 'claims'}>{items}</ul>
  );
}
