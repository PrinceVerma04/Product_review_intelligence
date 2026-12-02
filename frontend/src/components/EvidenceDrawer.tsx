import { useEffect, useId, useRef, type RefObject } from 'react';
import { createPortal } from 'react-dom';
import { useI18n } from '../i18n';
import { unique } from '../lib/format';
import { EvidenceCard } from './EvidenceCard';
import { useEvidence, type EvidenceRequest } from './evidenceContext';
import { Icon } from './Icon';

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

interface Props {
  request: EvidenceRequest | null;
  onClose: () => void;
}

/** Modal side panel listing evidence. Traps focus, closes on Esc and restores focus on close. */
export function EvidenceDrawer({ request, onClose }: Props) {
  const isOpen = request !== null;
  const panelRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const titleId = useId();

  useEffect(() => {
    if (!isOpen) return undefined;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeRef.current?.focus();
    document.body.classList.add('has-modal');

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== 'Tab' || !panelRef.current) return;
      const focusables = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (focusables.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusables[0]!;
      const last = focusables[focusables.length - 1]!;
      const active = document.activeElement;
      if (!panelRef.current.contains(active)) {
        event.preventDefault();
        first.focus();
      } else if (event.shiftKey && active === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && active === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.body.classList.remove('has-modal');
      if (previous && document.contains(previous)) previous.focus();
    };
  }, [isOpen]);

  // Move focus back to the top of the panel when its content is replaced while open.
  useEffect(() => {
    if (request) {
      panelRef.current?.querySelector('.drawer-body')?.scrollTo?.({ top: 0 });
    }
  }, [request]);

  if (!request) return null;

  return createPortal(
    <div className="drawer-root">
      <div className="drawer-backdrop" aria-hidden="true" onClick={onClose} />
      <div className="drawer" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={panelRef}>
        <DrawerContent request={request} titleId={titleId} closeRef={closeRef} onClose={onClose} />
      </div>
    </div>,
    document.body,
  );
}

function DrawerContent({
  request,
  titleId,
  closeRef,
  onClose,
}: {
  request: EvidenceRequest;
  titleId: string;
  closeRef: RefObject<HTMLButtonElement>;
  onClose: () => void;
}) {
  const { t, tn } = useI18n();
  const { lookup, isPending } = useEvidence();
  const groups = request.groups.filter((g) => g.ids.length > 0);

  return (
    <>
      <header className="drawer-head">
        <div className="drawer-heading">
          <p className="drawer-kicker">{t('drawer.kicker')}</p>
          <h2 id={titleId} lang={request.titleLang}>
            {request.title}
          </h2>
          {request.subtitle && <p className="drawer-subtitle">{request.subtitle}</p>}
        </div>
        <button ref={closeRef} type="button" className="icon-btn" onClick={onClose} aria-label={t('drawer.close')}>
          <Icon name="close" size={20} />
        </button>
      </header>
      <div className="drawer-body">
        {groups.length === 0 && <p className="muted">{t('drawer.empty')}</p>}
        {groups.map((group) => {
          const ids = unique(group.ids);
          return (
            <section key={group.key} className="drawer-group" aria-label={group.title ?? request.title}>
              {group.title && (
                <h3 className="drawer-group-title">
                  {group.title} <span className="muted">· {tn('drawer.count', ids.length)}</span>
                </h3>
              )}
              <ul className="evidence-list">
                {ids.map((id) => {
                  const evidence = lookup(id);
                  return (
                    <li key={id}>
                      {evidence ? (
                        <EvidenceCard evidence={evidence} />
                      ) : isPending(id) ? (
                        <p className="evidence-missing" role="status">
                          <Icon name="spinner" /> {t('drawer.loading')}
                        </p>
                      ) : (
                        <p className="evidence-missing">{t('drawer.missing', { id })}</p>
                      )}
                    </li>
                  );
                })}
              </ul>
            </section>
          );
        })}
      </div>
    </>
  );
}
