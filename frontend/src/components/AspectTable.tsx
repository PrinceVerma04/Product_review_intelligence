import { useI18n } from '../i18n';
import { htmlLang } from '../lib/format';
import type { AspectRow, Report } from '../types/api';
import { AgreementBadge, ConfidenceBadge, SentimentBadge } from './Badges';
import { SentimentLegend, StackedSentimentBar } from './Charts';
import { EvidenceChips } from './EvidenceChips';
import { useEvidence } from './evidenceContext';

export function AspectTable({ report }: { report: Report }) {
  const { t, tn } = useI18n();
  const { open, productName } = useEvidence();
  const isComparison = report.products.length > 1 || Boolean(report.comparison);

  const label = (row: AspectRow) => {
    const product = isComparison ? productName(row.product_key) : null;
    return product ? `${row.display} (${product})` : row.display;
  };

  const openRow = (row: AspectRow) => {
    const ek = row.evidence_keys ?? {};
    open({
      title: label(row),
      titleLang: htmlLang(report.language),
      subtitle: row.note ?? t('aspects.drawerSubtitle'),
      groups: [
        { key: 'reviewer', title: t('group.reviewer'), ids: ek.reviewer ?? [] },
        { key: 'positive', title: t('group.positive'), ids: ek.positive ?? [] },
        { key: 'negative', title: t('group.negative'), ids: ek.negative ?? [] },
        { key: 'mixed', title: t('group.mixed'), ids: ek.mixed ?? [] },
        { key: 'description', title: t('group.description'), ids: ek.description ?? [] },
      ],
    });
  };

  return (
    <section className="card" aria-labelledby="sec-aspects">
      <h2 id="sec-aspects" className="section-title">
        {t('section.aspects')}
      </h2>
      {report.aspects.length === 0 ? (
        <p className="empty">{t('empty.aspects')}</p>
      ) : (
        <>
          <div className="table-tools">
            <p className="muted small">{t('aspects.caption')}</p>
            <SentimentLegend />
          </div>
          <div className="table-wrap">
            <table className="aspect-table">
              <caption className="sr-only">{t('aspects.caption')}</caption>
              <thead>
                <tr>
                  <th scope="col">{t('aspects.col.aspect')}</th>
                  <th scope="col">{t('aspects.col.community')}</th>
                  <th scope="col">{t('aspects.col.reviewer')}</th>
                  <th scope="col">{t('aspects.col.agreement')}</th>
                  <th scope="col">{t('aspects.col.confidence')}</th>
                  <th scope="col">{t('aspects.col.sources')}</th>
                </tr>
              </thead>
              <tbody>
                {report.aspects.map((row) => (
                  <tr
                    key={`${row.product_key ?? '-'}:${row.aspect}`}
                    className={`aspect-row aspect-row--${row.sentiment}`}
                    onClick={() => openRow(row)}
                  >
                    <th scope="row" className="aspect-name-cell">
                      <button
                        type="button"
                        className="aspect-name"
                        onClick={(e) => {
                          e.stopPropagation();
                          openRow(row);
                        }}
                      >
                        {label(row)}
                      </button>
                      <SentimentBadge value={row.sentiment} size="sm" />
                    </th>
                    <td data-label={t('aspects.col.community')}>
                      <StackedSentimentBar counts={row.community} />
                      {row.community.independent > 0 && (
                        <span className="muted small">{tn('aspects.independent', row.community.independent)}</span>
                      )}
                    </td>
                    <td data-label={t('aspects.col.reviewer')}>
                      <SentimentBadge value={row.reviewer_stance} emptyLabel={t('aspects.notDiscussed')} size="sm" />
                    </td>
                    <td data-label={t('aspects.col.agreement')}>
                      <AgreementBadge value={row.agreement} />
                    </td>
                    <td data-label={t('aspects.col.confidence')}>
                      <ConfidenceBadge value={row.confidence} />
                    </td>
                    <td data-label={t('aspects.col.sources')}>
                      <EvidenceChips ids={row.evidence_ids} title={label(row)} max={3} compact />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
