/** Formatting and validation helpers shared by the UI. */

const VIDEO_ID_RE = /^[A-Za-z0-9_-]{11}$/;

/** Hosts accepted by the backend (`app/services/youtube/url.py`). */
const YOUTUBE_HOSTS = new Set([
  'youtube.com',
  'www.youtube.com',
  'm.youtube.com',
  'music.youtube.com',
  'gaming.youtube.com',
  'youtu.be',
  'www.youtu.be',
  'youtube-nocookie.com',
  'www.youtube-nocookie.com',
]);

const PATH_PREFIXES = ['/embed/', '/v/', '/shorts/', '/live/', '/e/'];

export const DEFAULT_MAX_URL_LENGTH = 2048;

export function isValidVideoId(value: string | null | undefined): value is string {
  return typeof value === 'string' && VIDEO_ID_RE.test(value);
}

/**
 * Return the 11-character video id for a YouTube URL (or a bare id), or `null` when the input
 * is not something the backend would accept. Mirrors the server-side parser.
 */
export function extractVideoId(raw: string, maxLength = DEFAULT_MAX_URL_LENGTH): string | null {
  const text = raw.trim();
  if (!text || text.length > maxLength || /\s/.test(text)) return null;
  if (VIDEO_ID_RE.test(text)) return text;

  const withScheme = /^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(text) ? text : `https://${text}`;
  let url: URL;
  try {
    url = new URL(withScheme);
  } catch {
    return null;
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return null;
  const host = url.hostname.toLowerCase();
  if (!YOUTUBE_HOSTS.has(host)) return null;

  let id: string | null = null;
  if (host.endsWith('youtu.be')) {
    id = url.pathname.replace(/^\/+/, '').split('/')[0] ?? null;
  } else if (url.pathname === '/watch' || url.pathname === '/watch/') {
    id = url.searchParams.get('v');
  } else {
    const prefix = PATH_PREFIXES.find((p) => url.pathname.startsWith(p));
    if (prefix) {
      id = url.pathname.slice(prefix.length).split('/')[0] ?? null;
    } else if (url.pathname.startsWith('/attribution_link')) {
      const inner = url.searchParams.get('u') ?? '';
      try {
        id = new URL(inner, 'https://www.youtube.com').searchParams.get('v');
      } catch {
        id = null;
      }
    }
  }
  return isValidVideoId(id) ? id : null;
}

/**
 * Links rendered by the UI must point at https://www.youtube.com/ (comment, timestamp and
 * video links all do). Anything else is not rendered as a link.
 */
export function safeYouTubeUrl(url: string | null | undefined): string | null {
  if (!url || !url.startsWith('https://www.youtube.com/')) return null;
  try {
    const parsed = new URL(url);
    if (
      parsed.protocol === 'https:' &&
      parsed.hostname === 'www.youtube.com' &&
      parsed.port === '' &&
      parsed.username === '' &&
      parsed.password === ''
    ) {
      return parsed.toString();
    }
  } catch {
    return null;
  }
  return null;
}

/** Thumbnails are only allowed from i.ytimg.com (matches the CSP img-src). */
export function safeThumbnailUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    if (parsed.protocol === 'https:' && parsed.hostname === 'i.ytimg.com') return parsed.toString();
  } catch {
    return null;
  }
  return null;
}

export function watchUrl(videoId: string, seconds?: number | null): string {
  let url = `https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}`;
  if (seconds !== undefined && seconds !== null && seconds >= 0) url += `&t=${Math.floor(seconds)}s`;
  return url;
}

/** 75 -> "1:15", 3725 -> "1:02:05". */
export function formatTimestamp(seconds: number | null | undefined): string {
  const total = Math.max(0, Math.floor(seconds ?? 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const ss = String(s).padStart(2, '0');
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`;
}

export function formatNumber(value: number | null | undefined, locale: string): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return new Intl.NumberFormat(locale).format(value);
}

/** 0.943 -> "94%". */
export function formatPercent(fraction: number | null | undefined, locale: string): string {
  if (fraction === null || fraction === undefined || Number.isNaN(fraction)) return '—';
  return new Intl.NumberFormat(locale, { style: 'percent', maximumFractionDigits: 0 }).format(fraction);
}

export function formatDate(iso: string | null | undefined, locale: string): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(date);
}

/** Round claimed usage durations ("35.0" days -> 35). */
export function formatDays(days: number): number {
  return Math.max(1, Math.round(days));
}

/** BCP-47 tag for content in a given analysis language, used for the `lang` attribute. */
export function htmlLang(language: string | null | undefined): string | undefined {
  switch (language) {
    case 'en':
      return 'en';
    case 'hi':
      return 'hi';
    case 'hinglish':
      return 'hi-Latn';
    default:
      return undefined;
  }
}

/** "after_sales" -> "After sales". Used only when no localised label exists. */
export function humanize(code: string): string {
  const text = code.replace(/[_-]+/g, ' ').trim();
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : code;
}

/** Evidence ids look like T3 (transcript), C12 (comment) or D1 (description). */
export const EVIDENCE_ID_RE = /^[TCD]\d{1,4}$/;

export function evidenceSourceOf(id: string): 'transcript' | 'comment' | 'description' | null {
  switch (id.charAt(0)) {
    case 'T':
      return 'transcript';
    case 'C':
      return 'comment';
    case 'D':
      return 'description';
    default:
      return null;
  }
}

/** Remove duplicates while keeping the first occurrence order. */
export function unique<T>(items: Iterable<T>): T[] {
  return Array.from(new Set(items));
}
