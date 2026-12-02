import { useId, useState, type FormEvent } from 'react';
import { useI18n } from '../i18n';
import { formatDate, formatNumber, formatPercent, formatTimestamp, htmlLang, safeThumbnailUrl } from '../lib/format';
import type { Report } from '../types/api';
import { Tag } from './Badges';
import { ExternalLink } from './ExternalLink';
import { Icon } from './Icon';

interface Props {
  report: Report;
  isSample: boolean;
  busy: boolean;
  onConfirmProduct: (productHint: string) => void;
}

export function ProductCard({ report, isSample, busy, onConfirmProduct }: Props) {
  const { t, code, locale } = useI18n();
  const { video, products, product_information: info } = report;
  const flags = info?.flags ?? {};
  const thumbnail = safeThumbnailUrl(video.thumbnail_url);
  const sponsored = Boolean(flags.is_sponsored);
  const paidPlacement = video.has_paid_product_placement === true || info?.has_paid_product_placement === true;
  const lang = htmlLang(report.language);

  return (
    <section className="card product-card" aria-labelledby="sec-product">
      <h2 id="sec-product" className="section-kicker">
        {t('section.product')}
      </h2>

      {report.needs_product_confirmation && (
        <ConfirmProduct
          initial={products.map((p) => p.name).join(' vs ')}
          busy={busy}
          onSubmit={onConfirmProduct}
        />
      )}

      <div className="product-layout">
        {thumbnail && (
          <img className="product-thumb" src={thumbnail} alt={t('product.thumbnailAlt')} width={160} height={90} loading="lazy" />
        )}
        <div className="product-main">
          {products.length === 0 ? (
            <p className="product-name">{t('product.unknown')}</p>
          ) : (
            <div className="product-list">
              {products.map((p, i) => (
                <div key={p.key} className="product-item">
                  {i > 0 && (
                    <span className="product-vs" aria-hidden="true">
                      {t('product.vs')}
                    </span>
                  )}
                  <div>
                    <p className="product-name">{p.name}</p>
                    <dl className="product-facts">
                      {p.brand && (
                        <div>
                          <dt>{t('product.brand')}</dt>
                          <dd>{p.brand}</dd>
                        </div>
                      )}
                      {(p.category ?? report.category) && (
                        <div>
                          <dt>{t('product.category')}</dt>
                          <dd>{code('category', p.category ?? report.category)}</dd>
                        </div>
                      )}
                      <div>
                        <dt>{t('product.confidence')}</dt>
                        <dd>
                          {formatPercent(p.confidence, locale)}
                          {p.source === 'user' && <span className="muted"> · {t('product.userConfirmed')}</span>}
                        </dd>
                      </div>
                    </dl>
                  </div>
                </div>
              ))}
            </div>
          )}

          <ul className="badge-row" aria-label={t('productInfo.disclosures')}>
            {isSample && (
              <li>
                <Tag tone="info">{t('badge.synthetic')}</Tag>
              </li>
            )}
            {sponsored && (
              <li>
                <Tag tone="warn">
                  <Icon name="alert" size={12} /> {t('badge.sponsored')}
                </Tag>
              </li>
            )}
            {paidPlacement && (
              <li>
                <Tag tone="warn">
                  <Icon name="alert" size={12} /> {t('badge.paidPlacement')}
                </Tag>
              </li>
            )}
            {flags.has_affiliate_links && (
              <li>
                <Tag tone="warn">{t('badge.affiliate')}</Tag>
              </li>
            )}
            {flags.review_unit_provided && (
              <li>
                <Tag tone="warn">{t('badge.reviewUnit')}</Tag>
              </li>
            )}
          </ul>

          <div className="video-meta">
            <p className="video-title">
              <ExternalLink href={video.url} fallback={<span>{video.title ?? video.id}</span>}>
                {video.title ?? video.id}
              </ExternalLink>
            </p>
            <p className="muted small">
              {[
                video.channel,
                video.published_at ? t('product.published', { date: formatDate(video.published_at, locale) }) : null,
                video.duration_seconds ? t('product.duration', { time: formatTimestamp(video.duration_seconds) }) : null,
                video.comment_count !== null
                  ? t('product.comments', { n: formatNumber(video.comment_count, locale) })
                  : null,
              ]
                .filter(Boolean)
                .join(' · ')}
            </p>
          </div>
        </div>
      </div>
      {report.disclaimer && (
        <p className="disclaimer" lang={lang}>
          <Icon name="info" size={14} /> {report.disclaimer}
        </p>
      )}
    </section>
  );
}

function ConfirmProduct({
  initial,
  busy,
  onSubmit,
}: {
  initial: string;
  busy: boolean;
  onSubmit: (hint: string) => void;
}) {
  const { t } = useI18n();
  const [value, setValue] = useState(initial);
  const inputId = useId();
  const helpId = useId();
  const trimmed = value.trim();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (trimmed) onSubmit(trimmed);
  };

  return (
    <form className="banner banner--warn confirm-product" onSubmit={submit}>
      <p className="banner-title">
        <Icon name="alert" /> {t('product.confirm.title')}
      </p>
      <p>{t('product.confirm.body')}</p>
      <div className="inline-form">
        <div className="field grow">
          <label htmlFor={inputId}>{t('product.confirm.label')}</label>
          <input
            id={inputId}
            type="text"
            value={value}
            maxLength={160}
            aria-describedby={helpId}
            onChange={(e) => setValue(e.target.value)}
          />
          <p id={helpId} className="help">
            {t('product.confirm.help')}
          </p>
        </div>
        <button type="submit" className="btn btn-primary" disabled={busy || !trimmed}>
          {t('product.confirm.submit')}
        </button>
      </div>
    </form>
  );
}
