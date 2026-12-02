import type { MouseEvent } from 'react';
import { useI18n } from '../i18n';
import { evidenceSourceOf, unique } from '../lib/format';
import { sourceIcon } from './Badges';
import { useEvidence } from './evidenceContext';
import { Icon } from './Icon';

interface Props {
  ids: string[];
  /** Drawer title when the "+N more" chip opens the full list. */
  title: string;
  titleLang?: string;
  max?: number;
  className?: string;
  /** Hide transcript timestamps (narrow table cells). */
  compact?: boolean;
}

/**
 * Small buttons for evidence ids (T3 / C12 / D1). Each opens the evidence drawer for that id;
 * the "+N" chip opens all of them.
 */
export function EvidenceChips({ ids, title, titleLang, max = 5, className, compact = false }: Props) {
  const { t, code } = useI18n();
  const { open, lookup } = useEvidence();
  const list = unique(ids);
  if (list.length === 0) return null;
  const shown = list.slice(0, max);
  const hidden = list.length - shown.length;

  const openOne = (event: MouseEvent, id: string) => {
    event.stopPropagation();
    open({ title: id, groups: [{ key: 'one', ids: [id] }] });
  };
  const openAll = (event: MouseEvent) => {
    event.stopPropagation();
    open({ title, titleLang, groups: [{ key: 'all', ids: list }] });
  };

  return (
    <span className={className ? `chips ${className}` : 'chips'}>
      {shown.map((id) => {
        const source = evidenceSourceOf(id);
        const ev = lookup(id);
        const time = source === 'transcript' && !compact ? ev?.timestamp : null;
        const sourceLabel = source ? code('source', source) : '';
        return (
          <button
            key={id}
            type="button"
            className={`chip chip--${source ?? 'other'}`}
            onClick={(e) => openOne(e, id)}
            aria-label={`${t('chip.open', { id })}${sourceLabel ? ` (${sourceLabel})` : ''}`}
            title={sourceLabel}
          >
            <Icon name={sourceIcon(source)} size={11} />
            <span>{id}</span>
            {time && <span className="chip-time">{time}</span>}
          </button>
        );
      })}
      {hidden > 0 && (
        <button
          type="button"
          className="chip chip--more"
          onClick={openAll}
          aria-label={t('chip.moreLabel', { n: list.length })}
        >
          {t('chip.more', { n: hidden })}
        </button>
      )}
    </span>
  );
}
