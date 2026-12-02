import { useI18n } from '../i18n';
import { formatTimestamp, watchUrl } from '../lib/format';
import type { ProductInformation, VideoInfo } from '../types/api';
import { EvidenceChips } from './EvidenceChips';
import { useEvidence } from './evidenceContext';
import { ExternalLink } from './ExternalLink';
import { Icon } from './Icon';
import { Section } from './ReportSections';

interface Props {
  info: ProductInformation;
  video: VideoInfo;
}

/** Creator-published description facts and disclosure flags (not user experience). */
export function ProductInfo({ info, video }: Props) {
  const { t, tn } = useI18n();
  const { aspectLabel } = useEvidence();
  const facts = info?.facts ?? [];
  const flags = info?.flags ?? {};
  const sponsored = Boolean(flags.is_sponsored) || info?.has_paid_product_placement === true;
  const chapters = flags.chapters ?? [];
  const prices = flags.prices ?? [];
  const hashtags = flags.hashtags ?? [];

  return (
    <Section id="sec-productinfo" title={t('section.productInfo')}>
      <p className="banner banner--info">
        <Icon name="info" size={16} /> {t('productInfo.note')}
      </p>
      <div className="two-col two-col--tight">
        <div>
          <h3 className="sub-title">{t('productInfo.facts')}</h3>
          {facts.length === 0 ? (
            <p className="empty">{t('empty.productInfo')}</p>
          ) : (
            <ul className="facts">
              {facts.map((fact) => (
                <li key={fact.evidence_id} className="fact">
                  <span className="fact-text">{fact.text}</span>
                  <span className="fact-meta">
                    {fact.aspects.length > 0 && (
                      <span className="muted small">{fact.aspects.map(aspectLabel).join(', ')}</span>
                    )}
                    <EvidenceChips ids={[fact.evidence_id]} title={fact.text} />
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div>
          <h3 className="sub-title">{t('productInfo.disclosures')}</h3>
          <ul className="plain-list disclosures">
            <li>
              {sponsored ? <Icon name="alert" size={14} /> : <Icon name="check" size={14} />}{' '}
              {sponsored ? t('productInfo.sponsoredYes') : t('productInfo.sponsoredNo')}
            </li>
            {flags.has_affiliate_links && (
              <li>
                <Icon name="alert" size={14} /> {t('productInfo.affiliateYes')}
              </li>
            )}
            {flags.review_unit_provided && (
              <li>
                <Icon name="alert" size={14} /> {t('productInfo.reviewUnit')}
              </li>
            )}
            {flags.links !== undefined && (
              <li>
                <Icon name="external" size={14} />{' '}
                {tn('productInfo.links', flags.links, {
                  a: flags.affiliate_links ?? 0,
                  s: flags.store_links ?? 0,
                })}
              </li>
            )}
          </ul>
          {prices.length > 0 && (
            <>
              <h3 className="sub-title">{t('productInfo.prices')}</h3>
              <p>{prices.join(' · ')}</p>
            </>
          )}
          {hashtags.length > 0 && (
            <>
              <h3 className="sub-title">{t('productInfo.hashtags')}</h3>
              <p className="muted">{hashtags.map((h) => `#${h}`).join(' ')}</p>
            </>
          )}
        </div>
      </div>
      {chapters.length > 0 && (
        <details className="chapters">
          <summary>
            {t('productInfo.chapters')} ({chapters.length})
          </summary>
          <ol className="chapter-list">
            {chapters.map((c) => (
              <li key={`${c.start_seconds}-${c.title}`}>
                <ExternalLink href={watchUrl(video.id, c.start_seconds)} icon="play" className="timestamp-link">
                  {formatTimestamp(c.start_seconds)}
                </ExternalLink>{' '}
                <span>{c.title}</span>
              </li>
            ))}
          </ol>
        </details>
      )}
    </Section>
  );
}
