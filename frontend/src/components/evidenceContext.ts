import { createContext, useContext } from 'react';
import type { Evidence } from '../types/api';

export interface EvidenceGroup {
  key: string;
  title?: string;
  ids: string[];
}

/** What the evidence drawer shows: a title plus one or more groups of evidence ids. */
export interface EvidenceRequest {
  title: string;
  /** BCP-47 tag when the title is report prose (claim text). */
  titleLang?: string;
  subtitle?: string;
  groups: EvidenceGroup[];
  /** Evidence objects that arrived outside the report (e.g. a chat answer). */
  items?: Evidence[];
}

export interface EvidenceContextValue {
  videoId: string;
  analysisId: string;
  reportLanguage: string;
  /** Open the evidence drawer. */
  open: (request: EvidenceRequest) => void;
  /** Resolve an id from the report, chat answers or the `/evidence` fallback. */
  lookup: (id: string) => Evidence | undefined;
  /** Fetch ids missing from `report.evidence` through `GET /videos/{id}/evidence`. */
  ensure: (ids: string[]) => void;
  /** Make evidence returned by other endpoints (chat) resolvable by id. */
  remember: (items: Evidence[]) => void;
  isPending: (id: string) => boolean;
  /** Localised display name of an aspect code (from the report). */
  aspectLabel: (aspect: string) => string;
  productName: (key: string | null | undefined) => string | null;
}

export const EvidenceContext = createContext<EvidenceContextValue | null>(null);

export function useEvidence(): EvidenceContextValue {
  const ctx = useContext(EvidenceContext);
  if (!ctx) throw new Error('useEvidence must be used inside <EvidenceProvider>');
  return ctx;
}
