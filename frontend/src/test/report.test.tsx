import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { ReportView } from '../components/ReportView';
import type { SummaryResponse } from '../types/api';
import { fixtures, jsonResponse, mockFetch, noop, renderWithI18n } from './helpers';

function renderReport(summary: SummaryResponse) {
  return renderWithI18n(
    <ReportView
      summary={summary}
      isSample
      busy={false}
      switching={null}
      onSwitchLanguage={noop}
      onConfirmProduct={noop}
      onRefresh={noop}
    />,
  );
}

const SECTION_ORDER = [
  'Product',
  'Analysis statistics',
  'Quick summary',
  'Pros',
  'Cons',
  'Aspect-wise feedback',
  'Reviewer perspective',
  'Community perspective',
  'Common user experiences',
  'Conflicting feedback',
  'Most useful comments',
  'Important transcript moments',
  'Product information',
  'Limitations',
  'About this report',
];

describe('report', () => {
  it('renders every section of summary_en.json in order', () => {
    mockFetch([]);
    renderReport(fixtures.summaryEn());

    const report = screen.getByRole('article', { name: 'Report' });
    const headings = SECTION_ORDER.map((name) => within(report).getByRole('heading', { level: 2, name }));
    expect(report.querySelectorAll('h2')).toHaveLength(SECTION_ORDER.length);
    headings.slice(1).forEach((heading, i) => {
      // each section heading follows the previous one in document order
      expect(headings[i]!.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });
    expect(screen.getByRole('heading', { level: 2, name: 'Ask about this video' })).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'Comparison' })).toBeNull();

    // product card
    expect(screen.getByText('Zenvo X5 Pro')).toBeTruthy();
    expect(screen.getByText('94%')).toBeTruthy();
    expect(screen.getByText('Synthetic sample')).toBeTruthy();
    expect(screen.getByText('Affiliate links')).toBeTruthy();

    // statistics row
    const stats = screen.getByRole('region', { name: 'Analysis statistics' });
    expect(within(stats).getByText('Comments analysed').nextElementSibling?.textContent).toBe('38');
    expect(within(stats).getByText('Spam filtered').nextElementSibling?.textContent).toBe('4');
    expect(within(stats).getByText('Instruction-like comments excluded').nextElementSibling?.textContent).toBe('1');
    expect(within(stats).getByText('Available')).toBeTruthy();
    expect(within(stats).getByText('Hinglish')).toBeTruthy();

    // codes are localised, prose is shown as is
    const aspects = screen.getByRole('table', { name: /Feedback per product aspect/ });
    const cameraRow = within(aspects).getByRole('button', { name: 'Camera' }).closest('tr')!;
    expect(within(cameraRow).getByText('Conflict')).toBeTruthy();
    expect(within(cameraRow).getByText('Moderate evidence')).toBeTruthy();
    expect(within(cameraRow).getByRole('img', { name: '0 positive, 1 mixed, 2 neutral, 3 negative' })).toBeTruthy();

    // transcript moment link
    const moment = screen.getByRole('link', { name: /\[2:50\] Watch this section/ });
    expect(moment.getAttribute('href')).toBe('https://www.youtube.com/watch?v=demoVideo01&t=170s');
    expect(moment.getAttribute('target')).toBe('_blank');
    expect(moment.getAttribute('rel')).toBe('noopener noreferrer');

    // useful comments carry the "claimed" wording
    const useful = screen.getByRole('region', { name: 'Most useful comments' });
    expect(within(useful).getAllByText('Claimed experience · 35 days').length).toBeGreaterThan(0);

    // footer
    expect(screen.getByText('Extractive (no LLM)')).toBeTruthy();
    const download = screen.getByRole('link', { name: /Download Markdown/ });
    expect(download.getAttribute('href')).toBe('/api/videos/demoVideo01/summary.md?language=en');
  });

  it('opens the evidence drawer with the cited evidence when a claim is clicked', async () => {
    mockFetch([]);
    const user = userEvent.setup();
    renderReport(fixtures.summaryEn());

    const claim = screen.getByRole('button', { name: /Battery: \d+ of \d+ independent comments are positive/ });
    await user.click(claim);

    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByRole('heading', { name: /Battery: \d+ of \d+ independent comments/ })).toBeTruthy();
    // cited comment with likes and a link to the comment
    expect(within(dialog).getByText(/Been using the X5 Pro for about 5 weeks now/)).toBeTruthy();
    expect(within(dialog).getByText('214 likes')).toBeTruthy();
    const commentLinks = within(dialog).getAllByRole('link', { name: /View comment on YouTube/ });
    expect(commentLinks[0]!.getAttribute('href')).toBe('https://www.youtube.com/watch?v=demoVideo01&lc=v1_c001');
    // the reviewer's transcript segment with its timestamp link
    expect(within(dialog).getByText(/So should you buy it\?/)).toBeTruthy();
    const watch = within(dialog).getByRole('link', { name: /Watch at 11:40/ });
    expect(watch.getAttribute('href')).toBe('https://www.youtube.com/watch?v=demoVideo01&t=700s');
    expect(within(dialog).getAllByText('Reviewer · transcript').length).toBeGreaterThan(0);

    // focus is inside the dialog; Esc closes it and returns focus to the claim
    expect(dialog.contains(document.activeElement)).toBe(true);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(claim);
  });

  it('keeps keyboard focus inside the evidence drawer', async () => {
    mockFetch([]);
    const user = userEvent.setup();
    renderReport(fixtures.summaryEn());

    await user.click(screen.getByRole('button', { name: /Display: 2 of 2 independent comments/ }));
    const dialog = screen.getByRole('dialog');
    const close = within(dialog).getByRole('button', { name: 'Close evidence panel' });
    expect(document.activeElement).toBe(close);
    await user.tab({ shift: true });
    expect(dialog.contains(document.activeElement)).toBe(true);
    for (let i = 0; i < 6; i += 1) await user.tab();
    expect(dialog.contains(document.activeElement)).toBe(true);
  });

  it('opens aspect evidence grouped by source when an aspect row is selected', async () => {
    mockFetch([]);
    const user = userEvent.setup();
    renderReport(fixtures.summaryEn());

    const table = screen.getByRole('table', { name: /Feedback per product aspect/ });
    await user.click(within(table).getByRole('button', { name: 'Battery' }));
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByRole('heading', { name: 'Battery' })).toBeTruthy();
    expect(within(dialog).getByText('Battery: community positive, reviewer positive.')).toBeTruthy();
    for (const group of ['Reviewer (transcript)', 'Positive comments', 'Negative comments', 'Video description']) {
      expect(within(dialog).getByRole('region', { name: group })).toBeTruthy();
    }
    expect(within(dialog).getByText('Battery: 5500 mAh, 80W wired charging (charger in box)')).toBeTruthy();
    expect(within(dialog).getAllByText('Creator-published').length).toBeGreaterThan(0);
  });

  it('shows both sides of a conflict without picking a winner', () => {
    mockFetch([]);
    renderReport(fixtures.summaryEn());
    const conflicts = screen.getByRole('region', { name: 'Conflicting feedback' });
    const items = within(conflicts).getAllByRole('listitem');
    expect(items.length).toBeGreaterThanOrEqual(3);
    const camera = items.find((li) => li.querySelector('h3')?.textContent === 'Camera')!;
    expect(within(camera).getByText('Reviewer vs community')).toBeTruthy();
    expect(within(camera).getByText('Reviewer')).toBeTruthy();
    expect(within(camera).getByText('Community')).toBeTruthy();
    expect(within(camera).getByText('4 independent comments')).toBeTruthy();
    expect(within(camera).getAllByRole('button', { name: /View this side’s evidence/ })).toHaveLength(2);
  });

  it('renders the comparison table for summary_comparison.json', () => {
    mockFetch([]);
    renderReport(fixtures.summaryComparison());

    expect(screen.getByRole('heading', { level: 2, name: 'Comparison' })).toBeTruthy();
    const table = screen.getByRole('table', { name: /compared across the products/ });
    const headers = within(table)
      .getAllByRole('columnheader')
      .map((h) => h.textContent);
    expect(headers).toEqual(['Aspect', 'Veltra Edge 9', 'Nimbus Pulse 9']);
    const rows = within(table).getAllByRole('row');
    expect(rows).toHaveLength(1 + 12);
    const camera = within(table).getByRole('rowheader', { name: 'Camera' }).closest('tr')!;
    expect(within(camera).getByText('+2 / −0 of 3')).toBeTruthy();
    expect(within(camera).getByText('+3 / −0 of 4')).toBeTruthy();
    // both products appear on the product card
    expect(screen.getAllByText('Veltra Edge 9').length).toBeGreaterThan(1);
    expect(screen.getByText('Sponsored')).toBeTruthy();
  });

  it('fetches evidence that is missing from report.evidence', async () => {
    const summary = fixtures.summaryComparison();
    const c2 = summary.report.evidence.C2!;
    delete summary.report.evidence.C2;
    const fetchMock = mockFetch([
      {
        path: /^\/api\/videos\/demoVideo06\/evidence\?keys=C2&analysis_id=/,
        respond: () => jsonResponse({ analysis_id: summary.analysis_id, items: [c2] }),
      },
    ]);
    renderReport(summary);

    const useful = screen.getByRole('region', { name: 'Most useful comments' });
    await waitFor(() => expect(within(useful).getByText(c2.text)).toBeTruthy());
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe('report details', () => {
  it('shows translations, LLM generation details and the product confirmation banner', async () => {
    mockFetch([]);
    const user = userEvent.setup();
    const summary = fixtures.summaryEn();
    summary.report.evidence.C2!.translated_text = 'I bought it 2 months ago. The battery is very good.';
    summary.report.generation = {
      ...summary.report.generation,
      method: 'llm',
      provider: 'anthropic',
      model: 'claude-test',
      validation: { kept: 20, dropped_count: 2 },
    };
    summary.report.needs_product_confirmation = true;
    const confirmed: string[] = [];
    renderWithI18n(
      <ReportView
        summary={summary}
        isSample={false}
        busy={false}
        switching={null}
        onSwitchLanguage={noop}
        onConfirmProduct={(hint) => confirmed.push(hint)}
        onRefresh={noop}
      />,
    );

    // original / translation toggle on a useful comment
    const useful = screen.getByRole('region', { name: 'Most useful comments' });
    const card = within(useful).getByRole('article', { name: 'C2' });
    expect(within(card).getByText('I bought it 2 months ago. The battery is very good.')).toBeTruthy();
    await user.click(within(card).getByRole('button', { name: 'Show original' }));
    const original = summary.report.evidence.C2!.text.slice(0, 30);
    expect(within(card).getByText((content) => content.includes(original))).toBeTruthy();
    expect(within(card).getByRole('button', { name: 'Show translation' }).getAttribute('aria-pressed')).toBe('true');

    // generation footer
    const footer = screen.getByRole('contentinfo', { name: 'About this report' });
    expect(within(footer).getByText('LLM')).toBeTruthy();
    expect(within(footer).getByText('anthropic / claude-test')).toBeTruthy();
    expect(within(footer).getByText('Unsupported claims removed').nextElementSibling?.textContent).toBe('2');

    // product confirmation re-submits with the corrected name
    const input = screen.getByLabelText('Product name');
    expect((input as HTMLInputElement).value).toBe('Zenvo X5 Pro');
    await user.clear(input);
    await user.type(input, 'Zenvo X5 Pro Max');
    await user.click(screen.getByRole('button', { name: 'Re-analyse with this product' }));
    expect(confirmed).toEqual(['Zenvo X5 Pro Max']);
  });
});
