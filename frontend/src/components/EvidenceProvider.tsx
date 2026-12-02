import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { api } from '../lib/api';
import { humanize } from '../lib/format';
import type { Evidence, Report } from '../types/api';
import { EvidenceDrawer } from './EvidenceDrawer';
import { EvidenceContext, type EvidenceContextValue, type EvidenceRequest } from './evidenceContext';

interface Props {
  report: Report;
  analysisId: string;
  children: ReactNode;
}

export function EvidenceProvider({ report, analysisId, children }: Props) {
  const [request, setRequest] = useState<EvidenceRequest | null>(null);
  const [version, setVersion] = useState(0);
  // Evidence fetched or remembered for THIS report; replaced when the report changes.
  const cache = useMemo(
    () => ({ store: new Map<string, Evidence>(), pending: new Set<string>(), failed: new Set<string>() }),
    [report],
  );
  const mounted = useRef(true);
  const videoId = report.video.id;

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const bump = useCallback(() => setVersion((v) => v + 1), []);

  const lookup = useCallback(
    (id: string) => report.evidence[id] ?? cache.store.get(id),
    // `version` makes consumers re-render when fetched evidence arrives.
    [report, cache, version],
  );

  const remember = useCallback(
    (items: Evidence[]) => {
      let changed = false;
      for (const item of items) {
        if (!report.evidence[item.key] && !cache.store.has(item.key)) {
          cache.store.set(item.key, item);
          changed = true;
        }
      }
      if (changed) bump();
    },
    [report, cache, bump],
  );

  const ensure = useCallback(
    (ids: string[]) => {
      const missing = ids.filter(
        (id) => !report.evidence[id] && !cache.store.has(id) && !cache.pending.has(id) && !cache.failed.has(id),
      );
      if (missing.length === 0) return;
      missing.forEach((id) => cache.pending.add(id));
      bump();
      api
        .evidence(videoId, missing, analysisId)
        .then((res) => {
          for (const item of res.items) cache.store.set(item.key, item);
          for (const id of missing) if (!cache.store.has(id)) cache.failed.add(id);
        })
        .catch(() => {
          for (const id of missing) cache.failed.add(id);
        })
        .finally(() => {
          missing.forEach((id) => cache.pending.delete(id));
          if (mounted.current) bump();
        });
    },
    [report, cache, videoId, analysisId, bump],
  );

  const isPending = useCallback((id: string) => cache.pending.has(id), [cache, version]);

  const aspectNames = useMemo(() => {
    const names = new Map<string, string>();
    for (const row of report.aspects) if (!names.has(row.aspect)) names.set(row.aspect, row.display);
    for (const row of report.comparison ?? []) if (!names.has(row.aspect)) names.set(row.aspect, row.display);
    for (const c of report.conflicts) if (!names.has(c.aspect)) names.set(c.aspect, c.display);
    for (const c of report.clusters) if (!names.has(c.aspect)) names.set(c.aspect, c.display);
    return names;
  }, [report]);

  const aspectLabel = useCallback((aspect: string) => aspectNames.get(aspect) ?? humanize(aspect), [aspectNames]);

  const productName = useCallback(
    (key: string | null | undefined) => (key ? (report.products.find((p) => p.key === key)?.name ?? null) : null),
    [report],
  );

  const open = useCallback(
    (next: EvidenceRequest) => {
      if (next.items?.length) remember(next.items);
      ensure(next.groups.flatMap((g) => g.ids));
      setRequest(next);
    },
    [remember, ensure],
  );

  const close = useCallback(() => setRequest(null), []);

  const value = useMemo<EvidenceContextValue>(
    () => ({
      videoId,
      analysisId,
      reportLanguage: report.language,
      open,
      lookup,
      ensure,
      remember,
      isPending,
      aspectLabel,
      productName,
    }),
    [videoId, analysisId, report.language, open, lookup, ensure, remember, isPending, aspectLabel, productName],
  );

  return (
    <EvidenceContext.Provider value={value}>
      {children}
      <EvidenceDrawer request={request} onClose={close} />
    </EvidenceContext.Provider>
  );
}
