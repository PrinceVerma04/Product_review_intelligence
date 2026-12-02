import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { ChatPanel } from '../components/ChatPanel';
import { EvidenceProvider } from '../components/EvidenceProvider';
import { fixtures, jsonResponse, mockFetch, renderWithI18n } from './helpers';

function renderChat() {
  const summary = fixtures.summaryEn();
  return renderWithI18n(
    <EvidenceProvider report={summary.report} analysisId={summary.analysis_id}>
      <ChatPanel videoId="demoVideo01" maxLength={500} />
    </EvidenceProvider>,
  );
}

describe('chat panel', () => {
  it('shows the answer with its newlines and opens the cited evidence', async () => {
    const chat = fixtures.chat();
    const fetchMock = mockFetch([
      { method: 'POST', path: '/api/videos/demoVideo01/chat', respond: () => jsonResponse(chat) },
    ]);
    const user = userEvent.setup();
    renderChat();

    await user.type(screen.getByLabelText('Your question'), 'Does it heat?');
    await user.click(screen.getByRole('button', { name: 'Ask' }));

    const answer = await screen.findByText(/Heating \/ thermals: community feedback is negative/);
    expect(answer.closest('.msg-text')?.textContent).toContain('\nPerformance: too few comments to judge');
    expect(answer.closest('.msg-text')?.getAttribute('lang')).toBe('en');

    // request body
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe('/api/videos/demoVideo01/chat');
    expect(JSON.parse(String(init?.body))).toEqual({ question: 'Does it heat?', language: 'auto' });

    // the first [Cn] id in the answer became an evidence chip
    const citedId = /\[(C\d+)\]/.exec(chat.answer)![1]!;
    const log = screen.getByRole('log');
    expect(within(log).getByRole('button', { name: `Open evidence ${citedId} (Comment)` })).toBeTruthy();
    expect(within(log).queryByText(`[${citedId}]`)).toBeNull();

    await user.click(within(log).getByRole('button', { name: `View evidence (${chat.evidence.length})` }));
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByRole('heading', { name: 'Evidence for: Does it heat?' })).toBeTruthy();
    expect(within(dialog).getByText(/I played Battle Arena Mobile at max settings/)).toBeTruthy();
    expect(within(dialog).getByRole('link', { name: /Watch at 2:50/ }).getAttribute('href')).toBe(
      'https://www.youtube.com/watch?v=demoVideo01&t=170s',
    );
    expect(within(dialog).getByText(/doubles as a hand warmer/)).toBeTruthy();
    expect(within(dialog).getByText('312 likes')).toBeTruthy();
  });

  it('sends a suggestion chip as the question', async () => {
    const fetchMock = mockFetch([
      {
        method: 'POST',
        path: '/api/videos/demoVideo01/chat',
        respond: () =>
          jsonResponse({
            answer: 'There is not enough evidence in this video to answer that.',
            language: 'hinglish',
            method: 'extractive',
            insufficient_evidence: true,
            evidence: [],
            intent: { aspects: [], sentiment: null, source: null, products: [] },
          }),
      },
    ]);
    const user = userEvent.setup();
    renderChat();

    await user.click(screen.getByRole('button', { name: 'Battery kaisi hai?' }));
    expect(await screen.findByText('Not enough evidence')).toBeTruthy();
    expect(JSON.parse(String(fetchMock.mock.calls[0]![1]?.body)).question).toBe('Battery kaisi hai?');
    expect(screen.queryByRole('button', { name: /View evidence/ })).toBeNull();
  });

  it('handles HTTP 429 with a friendly message', async () => {
    mockFetch([
      {
        method: 'POST',
        path: '/api/videos/demoVideo01/chat',
        respond: () =>
          jsonResponse({ error: { code: 'rate_limited', message: 'Too many requests. Please wait a moment and try again.' } }, 429),
      },
    ]);
    const user = userEvent.setup();
    renderChat();

    await user.type(screen.getByLabelText('Your question'), 'How is the battery?{Enter}');
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('You are asking questions faster than the server allows');
    expect(alert.textContent).not.toContain('{');
  });

  it('limits questions to 500 characters', async () => {
    mockFetch([]);
    const user = userEvent.setup();
    renderChat();
    const input = screen.getByLabelText('Your question') as HTMLTextAreaElement;
    expect(input.maxLength).toBe(500);
    await user.click(input);
    await user.paste('a'.repeat(520));
    expect(input.value).toHaveLength(500);
    expect(screen.getByText(/500\/500/)).toBeTruthy();
  });
});
