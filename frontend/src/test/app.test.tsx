import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { App } from '../App';
import errorJson from '../mocks/error.json';
import jobCompletedJson from '../mocks/job_completed.json';
import jobQueuedJson from '../mocks/job_queued.json';
import type { JobStatus } from '../types/api';
import { fixtures, jsonResponse, mockFetch, renderWithI18n, type MockRoute } from './helpers';

const metaRoutes: MockRoute[] = [
  { path: '/api/config', respond: () => jsonResponse(fixtures.config()) },
  { path: '/api/samples', respond: () => jsonResponse(fixtures.samples()) },
];

const DEVANAGARI = /[ऀ-ॿ]/;

describe('app', () => {
  it('reopens the report from ?v= and switches the UI to Hindi', async () => {
    window.history.replaceState(null, '', '/?v=demoVideo01&lang=hi');
    const hi = fixtures.summaryHi();
    mockFetch([
      ...metaRoutes,
      { path: '/api/videos/demoVideo01/summary?language=hi', respond: () => jsonResponse(hi) },
    ]);
    const user = userEvent.setup();
    renderWithI18n(<App pollIntervalMs={5} />, 'en');

    const claimText = hi.report.key_positives[0]!.text;
    const claim = await screen.findByRole('button', { name: new RegExp(claimText.slice(0, 20)) });
    expect(DEVANAGARI.test(claim.textContent ?? '')).toBe(true);
    expect(claim.getAttribute('lang')).toBe('hi');
    // UI is still English
    expect(screen.getByRole('heading', { name: 'Quick summary' })).toBeTruthy();

    const toggle = screen.getByRole('group', { name: 'Interface language' });
    await user.click(within(toggle).getByRole('button', { name: 'हिंदी' }));

    expect(within(toggle).getByRole('button', { name: 'हिंदी' }).getAttribute('aria-pressed')).toBe('true');
    expect(document.documentElement.lang).toBe('hi');
    for (const heading of ['त्वरित सारांश', 'खूबियाँ', 'कमियाँ', 'पहलू-वार राय', 'विरोधी राय', 'सबसे उपयोगी कमेंट्स', 'सीमाएँ']) {
      expect(screen.getByRole('heading', { name: heading })).toBeTruthy();
    }
    expect(screen.getByRole('heading', { name: 'इस वीडियो के बारे में पूछें' })).toBeTruthy();
    // codes are localised by the UI, report prose stays as generated
    expect(screen.getAllByText('असहमति').length).toBeGreaterThan(0);
    expect(screen.getByText(hi.report.quick_summary[0]!.text)).toBeTruthy();
    expect(window.location.search).toBe('?v=demoVideo01&lang=hi');
  });

  it('analyses a video: queued job, polling, then the report', async () => {
    const job = jobQueuedJson as JobStatus;
    const fetchMock = mockFetch([
      ...metaRoutes,
      { method: 'POST', path: '/api/analyze', respond: () => jsonResponse(job, 202) },
      { path: `/api/jobs/${job.job_id}`, respond: () => jsonResponse(jobCompletedJson) },
      { path: '/api/videos/demoVideo01/summary?language=auto', respond: () => jsonResponse(fixtures.summaryEn()) },
    ]);
    const user = userEvent.setup();
    renderWithI18n(<App pollIntervalMs={5} />);

    expect(await screen.findByText(/Only the sample videos work/)).toBeTruthy();
    await user.type(screen.getByLabelText('YouTube video URL or ID'), 'https://www.youtube.com/watch?v=demoVideo01');
    await user.click(screen.getByRole('button', { name: 'Analyse' }));

    expect(await screen.findByRole('heading', { name: 'Quick summary' })).toBeTruthy();
    const analyzeCall = fetchMock.mock.calls.find(([url]) => url === '/api/analyze')!;
    expect(JSON.parse(String(analyzeCall[1]?.body))).toEqual({
      url: 'https://www.youtube.com/watch?v=demoVideo01',
      language: 'auto',
      refresh: false,
    });
    expect(fetchMock.mock.calls.some(([url]) => url === `/api/jobs/${job.job_id}`)).toBe(true);
    await waitFor(() => expect(window.location.search).toBe('?v=demoVideo01&lang=en'));
  });

  it('shows the stage checklist while a job runs', async () => {
    const running: JobStatus = {
      ...(jobQueuedJson as JobStatus),
      status: 'running',
      stage: 'fetch_comments',
      progress: 0.3,
      stages: (jobQueuedJson as JobStatus).stages.map((s, i) => ({ ...s, state: i < 2 ? 'done' : i === 2 ? 'active' : 'pending' })),
    };
    mockFetch([
      ...metaRoutes,
      { method: 'POST', path: '/api/analyze', respond: () => jsonResponse(running, 202) },
      { path: `/api/jobs/${running.job_id}`, respond: () => jsonResponse(running) },
    ]);
    const user = userEvent.setup();
    renderWithI18n(<App pollIntervalMs={50} />);

    await user.click(await screen.findByRole('button', { name: /Zenvo X5 Pro Review/ }));
    const bar = await screen.findByRole('progressbar');
    expect(bar.getAttribute('aria-valuenow')).toBe('30');
    const active = screen.getByText('Fetching comments').closest('li')!;
    expect(active.className).toContain('stage--active');
    expect(within(active).getByText('in progress')).toBeTruthy();
    expect(screen.getAllByText('Synthetic sample').length).toBe(6);
  });

  it('validates the URL on the client and shows API error messages', async () => {
    const fetchMock = mockFetch([
      ...metaRoutes,
      { method: 'POST', path: '/api/analyze', respond: () => jsonResponse(errorJson, 400) },
    ]);
    const user = userEvent.setup();
    renderWithI18n(<App pollIntervalMs={5} />);

    const input = screen.getByLabelText('YouTube video URL or ID');
    await user.type(input, 'https://vimeo.com/12345');
    await user.click(screen.getByRole('button', { name: 'Analyse' }));
    expect(screen.getByRole('alert').textContent).toContain('That is not a YouTube video link');
    expect(input.getAttribute('aria-invalid')).toBe('true');
    expect(fetchMock.mock.calls.some(([url]) => url === '/api/analyze')).toBe(false);

    await user.clear(input);
    await user.type(input, 'youtu.be/dQw4w9WgXcQ');
    await user.click(screen.getByRole('button', { name: 'Analyse' }));
    const failure = await screen.findByText(errorJson.error.message);
    expect(failure).toBeTruthy();
    expect(document.body.textContent).not.toContain('"error"');
    expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy();
  });

  it('generates a missing report language, then updates the URL', async () => {
    window.history.replaceState(null, '', '/?v=demoVideo01&lang=en');
    let hiReady = false;
    const summaryJob: JobStatus = {
      ...(jobQueuedJson as JobStatus),
      job_id: 'summary-job-1',
      job_type: 'summary',
    };
    mockFetch([
      ...metaRoutes,
      { path: '/api/videos/demoVideo01/summary?language=en', respond: () => jsonResponse(fixtures.summaryEn()) },
      {
        path: '/api/videos/demoVideo01/summary?language=hi',
        respond: () =>
          hiReady
            ? jsonResponse(fixtures.summaryHi())
            : jsonResponse({ error: { code: 'not_found', message: "No summary in 'hi' yet." } }, 404),
      },
      { method: 'POST', path: '/api/videos/demoVideo01/summary', respond: () => jsonResponse(summaryJob, 202) },
      {
        path: '/api/jobs/summary-job-1',
        respond: () => {
          hiReady = true;
          return jsonResponse({ ...(jobCompletedJson as JobStatus), job_id: 'summary-job-1', job_type: 'summary' });
        },
      },
    ]);
    const user = userEvent.setup();
    renderWithI18n(<App pollIntervalMs={5} />);

    await screen.findByRole('heading', { name: 'Quick summary' });
    const switcher = screen.getByRole('group', { name: 'Report language' });
    await user.click(within(switcher).getByRole('button', { name: 'Hindi' }));

    expect(await screen.findByText(fixtures.summaryHi().report.quick_summary[0]!.text)).toBeTruthy();
    expect(within(screen.getByRole('group', { name: 'Report language' })).getByRole('button', { name: 'Hindi' }).getAttribute('aria-pressed')).toBe('true');
    expect(window.location.search).toBe('?v=demoVideo01&lang=hi');
  });

  it('shows the analyse form when a shared video has not been analysed', async () => {
    window.history.replaceState(null, '', '/?v=dQw4w9WgXcQ&lang=en');
    mockFetch([...metaRoutes]);
    renderWithI18n(<App pollIntervalMs={5} />);

    expect(await screen.findByText(/This video has not been analysed yet/)).toBeTruthy();
    expect((screen.getByLabelText('YouTube video URL or ID') as HTMLInputElement).value).toBe('dQw4w9WgXcQ');
  });
});
