import { useI18n } from '../i18n';
import { htmlLang } from '../lib/format';
import type { ComparisonRow, Product } from '../types/api';
import { ConfidenceBadge, SentimentBadge } from './Badges';
import { EvidenceChips } from './EvidenceChips';

interface Props {
  rows: ComparisonRow[];
  products: Product[];
  reportLanguage: string;
}

/** Aspects (rows) compared across products (columns). */
export function ComparisonTable({ rows, products, reportLanguage }: Props) {
  const { t } = useI18n();
  const lang = htmlLang(reportLanguage);

  return (
    <section className="card" aria-labelledby="sec-comparison">
      <h2 id="sec-comparison" className="section-title">
        {t('section.comparison')}
      </h2>
      <p className="muted small">{t('comparison.caption')}</p>
      <div className="table-scroll" role="region" aria-labelledby="sec-comparison" tabIndex={0}>
        <table className="cmp-table">
          <caption className="sr-only">{t('comparison.caption')}</caption>
          <thead>
            <tr>
              <th scope="col">{t('aspects.col.aspect')}</th>
              {products.map((p) => (
                <th scope="col" key={p.key}>
                  {p.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.aspect}>
                <th scope="row" lang={lang}>
                  {row.display}
                </th>
                {products.map((p) => {
                  const cell = row.products[p.key];
                  if (!cell) {
                    return (
                      <td key={p.key} className="muted small">
                        {t('comparison.notCovered')}
                      </td>
                    );
                  }
                  return (
                    <td key={p.key}>
                      <div className="cmp-cell">
                        <SentimentBadge value={cell.community_sentiment} prefix={t('comparison.community')} size="sm" />
                        <span className="small">
                          {t('comparison.counts', { pos: cell.positive, neg: cell.negative, n: cell.independent })}
                        </span>
                        <SentimentBadge
                          value={cell.reviewer_stance}
                          prefix={t('comparison.reviewer')}
                          emptyLabel={t('aspects.notDiscussed')}
                          size="sm"
                        />
                        <ConfidenceBadge value={cell.confidence} />
                        <EvidenceChips ids={cell.evidence_ids} title={`${row.display} · ${p.name}`} titleLang={lang} max={3} />
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
