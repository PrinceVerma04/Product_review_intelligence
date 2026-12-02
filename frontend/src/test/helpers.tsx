import { render } from '@testing-library/react';
import type { ReactElement } from 'react';
import { vi } from 'vitest';
import { I18nProvider, type UiLanguage } from '../i18n';
import chatJson from '../mocks/chat.json';
import configJson from '../mocks/config.json';
import samplesJson from '../mocks/samples.json';
import summaryComparisonJson from '../mocks/summary_comparison.json';
import summaryEnJson from '../mocks/summary_en.json';
import summaryHiJson from '../mocks/summary_hi.json';
import type { ChatResponse, PublicConfig, SampleVideo, SummaryResponse } from '../types/api';

const clone = <T,>(value: unknown): T => JSON.parse(JSON.stringify(value)) as T;

export const fixtures = {
  summaryEn: () => clone<SummaryResponse>(summaryEnJson),
  summaryHi: () => clone<SummaryResponse>(summaryHiJson),
  summaryComparison: () => clone<SummaryResponse>(summaryComparisonJson),
  chat: () => clone<ChatResponse>(chatJson),
  config: () => clone<PublicConfig>(configJson),
  samples: () => clone<SampleVideo[]>(samplesJson),
};

export function renderWithI18n(ui: ReactElement, lang: UiLanguage = 'en') {
  return render(<I18nProvider initialLang={lang}>{ui}</I18nProvider>);
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

export interface MockRoute {
  method?: 'GET' | 'POST';
  /** Matched against the request path + query, e.g. `/api/videos/demoVideo01/summary?language=en`. */
  path: string | RegExp;
  respond: (url: string, init?: RequestInit) => Response | Promise<Response>;
}

/** Stub `fetch` with a small router. Unmatched requests fail the way the backend does (404 JSON). */
export function mockFetch(routes: MockRoute[]) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const method = (init?.method ?? 'GET').toUpperCase();
    const route = routes.find(
      (r) => (r.method ?? 'GET') === method && (typeof r.path === 'string' ? r.path === url : r.path.test(url)),
    );
    if (!route) {
      return jsonResponse({ error: { code: 'not_found', message: `No mock for ${method} ${url}` } }, 404);
    }
    return route.respond(url, init);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

export const noop = () => undefined;
