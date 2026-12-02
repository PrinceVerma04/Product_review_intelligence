import { describe, expect, it } from 'vitest';
import { extractVideoId, formatTimestamp, safeThumbnailUrl, safeYouTubeUrl } from '../lib/format';
import { buildSearch, readUrlState } from '../lib/urlState';

describe('extractVideoId (YouTube URL validation)', () => {
  it.each([
    ['dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
    ['demoVideo01', 'demoVideo01'],
    ['  dQw4w9WgXcQ  ', 'dQw4w9WgXcQ'],
    ['https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
    ['https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s&list=PL123', 'dQw4w9WgXcQ'],
    ['http://youtube.com/watch?v=dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
    ['www.youtube.com/watch?v=dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
    ['https://m.youtube.com/watch?v=dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
    ['https://youtu.be/dQw4w9WgXcQ?t=10', 'dQw4w9WgXcQ'],
    ['youtu.be/dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
    ['https://www.youtube.com/shorts/dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
    ['https://www.youtube.com/embed/dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
    ['https://www.youtube.com/live/dQw4w9WgXcQ?feature=share', 'dQw4w9WgXcQ'],
    ['https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
  ])('accepts %s', (input, expected) => {
    expect(extractVideoId(input)).toBe(expected);
  });

  it.each([
    '',
    '   ',
    'hello world',
    'dQw4w9WgXc',
    'dQw4w9WgXcQQ',
    'https://vimeo.com/123456',
    'https://www.youtube.com/watch?v=short',
    'https://www.youtube.com/channel/UC1234567890',
    'https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ',
    'https://youtube.com@evil.com/watch?v=dQw4w9WgXcQ',
    'javascript:alert(1)',
    'ftp://youtube.com/watch?v=dQw4w9WgXcQ',
    'https://www.youtube.com/watch?v=dQw4w9WgXcQ extra',
  ])('rejects %j', (input) => {
    expect(extractVideoId(input)).toBeNull();
  });

  it('rejects URLs longer than the configured limit', () => {
    const long = `https://www.youtube.com/watch?v=dQw4w9WgXcQ&x=${'a'.repeat(100)}`;
    expect(extractVideoId(long, 50)).toBeNull();
    expect(extractVideoId(long, 2048)).toBe('dQw4w9WgXcQ');
  });
});

describe('safe link helpers', () => {
  it('only allows https://www.youtube.com/ links', () => {
    expect(safeYouTubeUrl('https://www.youtube.com/watch?v=demoVideo01&lc=v1_c001')).toBe(
      'https://www.youtube.com/watch?v=demoVideo01&lc=v1_c001',
    );
    expect(safeYouTubeUrl('http://www.youtube.com/watch?v=demoVideo01')).toBeNull();
    expect(safeYouTubeUrl('https://youtube.com/watch?v=demoVideo01')).toBeNull();
    expect(safeYouTubeUrl('https://www.youtube.com.evil.com/watch?v=x')).toBeNull();
    expect(safeYouTubeUrl('https://www.youtube.com@evil.com/')).toBeNull();
    expect(safeYouTubeUrl('javascript:alert(1)')).toBeNull();
    expect(safeYouTubeUrl(null)).toBeNull();
  });

  it('only allows thumbnails from i.ytimg.com', () => {
    expect(safeThumbnailUrl('https://i.ytimg.com/vi/abc/hqdefault.jpg')).toBe('https://i.ytimg.com/vi/abc/hqdefault.jpg');
    expect(safeThumbnailUrl('https://example.com/a.jpg')).toBeNull();
    expect(safeThumbnailUrl('http://i.ytimg.com/vi/abc/hqdefault.jpg')).toBeNull();
  });
});

describe('formatTimestamp', () => {
  it('formats seconds like YouTube', () => {
    expect(formatTimestamp(0)).toBe('0:00');
    expect(formatTimestamp(75)).toBe('1:15');
    expect(formatTimestamp(762.9)).toBe('12:42');
    expect(formatTimestamp(3725)).toBe('1:02:05');
  });
});

describe('URL state', () => {
  it('reads ?v and ?lang and ignores invalid values', () => {
    expect(readUrlState('?v=demoVideo01&lang=hi')).toEqual({ videoId: 'demoVideo01', lang: 'hi' });
    expect(readUrlState('?v=bad&lang=fr')).toEqual({ videoId: null, lang: 'auto' });
    expect(readUrlState('')).toEqual({ videoId: null, lang: 'auto' });
  });

  it('builds the query string', () => {
    expect(buildSearch({ videoId: 'demoVideo06', lang: 'hinglish' })).toBe('?v=demoVideo06&lang=hinglish');
    expect(buildSearch({ videoId: null, lang: 'en' })).toBe('');
  });
});
