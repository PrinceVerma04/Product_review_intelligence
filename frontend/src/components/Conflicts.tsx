import { useI18n } from '../i18n';
import { htmlLang } from '../lib/format';
import type { Conflict, ConflictSide, Report } from '../types/api';
import { SentimentBadge } from './Badges';
import { EvidenceChips } from './EvidenceChips';
import { useEvidence } from './evidenceContext';
import { Section } from './ReportSections';

function sideCount(side: ConflictSide): number | null {
  if (side.label === 'description') return side.description_mentions ?? side.count ?? null;
  return side.count ?? null;
}

function SidePanel({ side, letter, conflictTitle, lang }: { side: ConflictSide; letter: 'A' | 'B'; conflictTitle: string; lang?: string }) {
  const { t, tn, code } = useI18n();
  const { open } = useEvidence();
  const ids = side.evidence_keys ?? [];
  const count = sideCount(side);
  const sideLabel = code('side', side.label);
  const countBase =
    side.label === 'reviewer' || side.label === 'community' || side.label === 'description'
      ? `conflict.count.${side.label}`
      : null;

  return (
    <div className="conflict-side">
      <p className="conflict-side-label">
        <span className="side-letter" aria-hidden="true">
          {letter}
        </span>
        {sideLabel}
      </p>
      <SentimentBadge value={side.sentiment} />
      {count !== null && countBase && <p className="small muted">{tn(countBase, count)}</p>}
      {ids.length > 0 && (
        <>
          <EvidenceChips ids={ids} title={`${conflictTitle} · ${sideLabel}`} titleLang={lang} max={4} />
          <button
            type="button"
            className="btn btn-quiet btn-sm"
            onClick={() =>
              open({
                title: `${conflictTitle} · ${sideLabel}`,
                titleLang: lang,
                groups: [{ key: `side-${letter}`, title: sideLabel, ids }],
              })
            }
          >
            {t('conflict.viewSide')}
          </button>
        </>
      )}
    </div>
  );
}

function ConflictCard({ conflict, report }: { conflict: Conflict; report: Report }) {
  const { t, code } = useI18n();
  const { productName } = useEvidence();
  const lang = htmlLang(report.language);
  const product = report.products.length > 1 ? productName(conflict.product_key) : null;
  const title = product ? `${conflict.display} (${product})` : conflict.display;

  return (
    <li className="conflict">
      <div className="conflict-head">
        <h3 className="conflict-title" lang={lang}>
          {title}
        </h3>
        <span className="badge badge--tag">{code('conflict.type', conflict.type)}</span>
      </div>
      <p className="conflict-text" lang={lang}>
        {conflict.text}
      </p>
      <div className="conflict-sides">
        <SidePanel side={conflict.side_a} letter="A" conflictTitle={title} lang={lang} />
        <span className="conflict-vs" aria-hidden="true">
          {t('conflict.vs')}
        </span>
        <SidePanel side={conflict.side_b} letter="B" conflictTitle={title} lang={lang} />
      </div>
    </li>
  );
}

/** Conflicting feedback: both sides with equal weight; the UI never picks a winner. */
export function Conflicts({ report }: { report: Report }) {
  const { t } = useI18n();
  return (
    <Section id="sec-conflicts" title={t('section.conflicts')}>
      {report.conflicts.length === 0 ? (
        <p className="empty">{t('empty.conflicts')}</p>
      ) : (
        <>
          <p className="muted small">{t('conflict.neutralNote')}</p>
          <ul className="conflicts">
            {report.conflicts.map((c) => (
              <ConflictCard key={`${c.product_key ?? '-'}:${c.aspect}:${c.type}`} conflict={c} report={report} />
            ))}
          </ul>
        </>
      )}
    </Section>
  );
}
