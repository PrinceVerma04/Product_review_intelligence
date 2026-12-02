import type { ReactNode } from 'react';
import { useI18n } from '../i18n';
import type { Agreement, Confidence, EvidenceSource } from '../types/api';
import { Icon, type IconName } from './Icon';

/** Glyphs make sentiment readable without colour. */
const SENTIMENT_GLYPH: Record<string, string> = {
  positive: '+',
  negative: '−',
  mixed: '±',
  neutral: '○',
  insufficient: '?',
  claim: '“',
};

export function sentimentClass(value: string | null | undefined): string {
  switch (value) {
    case 'positive':
    case 'negative':
    case 'mixed':
    case 'neutral':
    case 'claim':
      return value;
    default:
      return 'insufficient';
  }
}

export function SentimentGlyph({ value }: { value: string | null | undefined }) {
  const cls = sentimentClass(value);
  return (
    <span className={`glyph glyph--${cls}`} aria-hidden="true">
      {SENTIMENT_GLYPH[cls]}
    </span>
  );
}

interface SentimentBadgeProps {
  value: string | null | undefined;
  /** Shown when `value` is null (e.g. reviewer did not discuss the aspect). */
  emptyLabel?: string;
  prefix?: string;
  size?: 'sm' | 'md';
}

export function SentimentBadge({ value, emptyLabel, prefix, size = 'md' }: SentimentBadgeProps) {
  const { code } = useI18n();
  if (!value && emptyLabel) {
    return <span className={`badge badge--muted badge--${size}`}>{prefix ? `${prefix}: ${emptyLabel}` : emptyLabel}</span>;
  }
  const cls = sentimentClass(value);
  const label = code('sentiment', value ?? 'insufficient');
  return (
    <span className={`badge badge--sent badge--${cls} badge--${size}`}>
      <SentimentGlyph value={value} />
      <span>{prefix ? `${prefix}: ${label}` : label}</span>
    </span>
  );
}

const CONFIDENCE_LEVEL: Record<string, number> = { high: 3, moderate: 2, limited: 1 };

export function ConfidenceBadge({ value }: { value: Confidence | string | null | undefined }) {
  const { code } = useI18n();
  const level = CONFIDENCE_LEVEL[value ?? ''] ?? 0;
  return (
    <span className={`badge badge--conf badge--conf-${value ?? 'none'}`}>
      <span className="meter" aria-hidden="true">
        {[1, 2, 3].map((i) => (
          <span key={i} className={i <= level ? 'meter-bar meter-bar--on' : 'meter-bar'} />
        ))}
      </span>
      <span>{code('confidence', value)}</span>
    </span>
  );
}

const AGREEMENT_GLYPH: Record<string, string> = {
  agree: '=',
  conflict: '≠',
  partial: '≈',
  reviewer_only: 'R',
  community_only: 'C',
  none: '·',
};

export function AgreementBadge({ value }: { value: Agreement | string | null | undefined }) {
  const { code } = useI18n();
  const key = value ?? 'none';
  return (
    <span className={`badge badge--agree badge--agree-${key}`}>
      <span className="glyph glyph--agree" aria-hidden="true">
        {AGREEMENT_GLYPH[key] ?? '·'}
      </span>
      <span>{code('agreement', key)}</span>
    </span>
  );
}

const SOURCE_ICON: Record<EvidenceSource, IconName> = {
  transcript: 'play',
  comment: 'comment',
  description: 'doc',
};

export function SourceBadge({ source }: { source: EvidenceSource }) {
  const { code } = useI18n();
  return (
    <span className={`badge badge--source badge--source-${source}`}>
      <Icon name={SOURCE_ICON[source] ?? 'doc'} size={13} />
      <span>{code('source', source)}</span>
    </span>
  );
}

export function LanguageBadge({ language }: { language: string | null | undefined }) {
  const { code } = useI18n();
  if (!language) return null;
  return <span className="badge badge--lang">{code('lang', language, language.toUpperCase())}</span>;
}

export function Tag({ children, tone = 'default', title }: { children: ReactNode; tone?: 'default' | 'warn' | 'info'; title?: string }) {
  return (
    <span className={`badge badge--tag badge--tone-${tone}`} title={title}>
      {children}
    </span>
  );
}

export function sourceIcon(source: EvidenceSource | null): IconName {
  return source ? SOURCE_ICON[source] : 'doc';
}
