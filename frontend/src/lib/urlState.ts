import { OUTPUT_LANGUAGES, type OutputLanguage } from '../types/api';
import { isValidVideoId } from './format';

/** Report state kept in the address bar: `?v=<videoId>&lang=<lang>`. */
export interface UrlState {
  videoId: string | null;
  lang: OutputLanguage;
}

export function parseOutputLanguage(value: string | null | undefined): OutputLanguage {
  return OUTPUT_LANGUAGES.includes(value as OutputLanguage) ? (value as OutputLanguage) : 'auto';
}

export function readUrlState(search: string = window.location.search): UrlState {
  const params = new URLSearchParams(search);
  const v = params.get('v');
  return {
    videoId: isValidVideoId(v) ? v : null,
    lang: parseOutputLanguage(params.get('lang')),
  };
}

export function buildSearch(state: UrlState): string {
  if (!state.videoId) return '';
  const params = new URLSearchParams({ v: state.videoId, lang: state.lang });
  return `?${params.toString()}`;
}

/** Update the address bar. `replace` avoids adding a history entry. */
export function writeUrlState(state: UrlState, replace = false): void {
  const search = buildSearch(state);
  if (search === window.location.search) return;
  const url = `${window.location.pathname}${search}${window.location.hash}`;
  if (replace) window.history.replaceState(null, '', url);
  else window.history.pushState(null, '', url);
}
