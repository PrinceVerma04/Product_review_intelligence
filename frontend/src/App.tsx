import { useCallback, useEffect, useRef, useState } from 'react';
import { AnalyzeForm } from './components/AnalyzeForm';
import { describeError } from './components/errors';
import { Header } from './components/Header';
import { Icon } from './components/Icon';
import { JobProgress } from './components/JobProgress';
import { ReportView, type LanguageSwitchState } from './components/ReportView';
import { useI18n, type MessageKey } from './i18n';
import {
  ApiError,
  DEFAULT_POLL_INTERVAL_MS,
  JobFailedError,
  api,
  isAbortError,
  loadOrGenerateSummary,
  pollJob,
} from './lib/api';
import { readUrlState, writeUrlState } from './lib/urlState';
import type {
  AnalyzeRequest,
  JobStatus,
  OutputLanguage,
  PublicConfig,
  Report,
  ReportLanguage,
  SampleVideo,
  SummaryResponse,
} from './types/api';

type Purpose = 'analyze' | 'summary';

type Phase =
  | { kind: 'idle' }
  | { kind: 'submitting' }
  | { kind: 'loading' }
  | { kind: 'running'; job: JobStatus; purpose: Purpose }
  | { kind: 'failed'; job: JobStatus | null; purpose: Purpose; error: unknown }
  | { kind: 'ready' };

export interface AppProps {
  /** Interval for polling `GET /jobs/{id}` (tests use a short one). */
  pollIntervalMs?: number;
}

/** Product names confirmed by the user are re-sent as `product_hint` when refreshing. */
function confirmedProductHint(report: Report): string | undefined {
  const products = report.products;
  if (products.length > 0 && products.every((p) => p.source === 'user')) {
    return products.map((p) => p.name).join(' vs ');
  }
  return undefined;
}

function StatusLine({ text }: { text: string }) {
  return (
    <p className="status-line card" role="status">
      <Icon name="spinner" /> {text}
    </p>
  );
}

export function App({ pollIntervalMs = DEFAULT_POLL_INTERVAL_MS }: AppProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const initial = useRef(readUrlState());
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [samples, setSamples] = useState<SampleVideo[]>([]);
  const [formUrl, setFormUrl] = useState(initial.current.videoId ?? '');
  const [formLang, setFormLang] = useState<OutputLanguage>(initial.current.lang);
  const [phase, setPhase] = useState<Phase>(initial.current.videoId ? { kind: 'loading' } : { kind: 'idle' });
  const [summary, setSummary] = useState<SummaryResponse | null>(null);
  const [notice, setNotice] = useState<MessageKey | null>(null);
  const [switching, setSwitching] = useState<LanguageSwitchState | null>(null);
  const [announcement, setAnnouncement] = useState('');
  const flow = useRef<AbortController | null>(null);
  const lastAction = useRef<(() => void) | null>(null);
  const summaryRef = useRef<SummaryResponse | null>(null);
  summaryRef.current = summary;
  const tRef = useRef(t);
  tRef.current = t;

  /** Start a new user flow, cancelling any request or polling still running. */
  const beginFlow = useCallback(() => {
    flow.current?.abort();
    const controller = new AbortController();
    flow.current = controller;
    return controller.signal;
  }, []);

  const showSummary = useCallback((next: SummaryResponse) => {
    setSummary(next);
    setPhase({ kind: 'ready' });
    setSwitching(null);
    setNotice(null);
    // Replace (not push): the entry for this video was created when the flow started.
    writeUrlState({ videoId: next.report.video.id, lang: next.language }, true);
    setAnnouncement(tRef.current('progress.ready'));
  }, []);

  /** Open `?v=` from the address bar: fetch the summary, generating the language if needed. */
  const openVideo = useCallback(
    async (videoId: string, language: OutputLanguage) => {
      const signal = beginFlow();
      lastAction.current = () => void openVideo(videoId, language);
      setNotice(null);
      setSwitching(null);
      setSummary(null);
      setFormUrl(videoId);
      setPhase({ kind: 'loading' });
      try {
        const result = await loadOrGenerateSummary(videoId, language, {
          signal,
          pollIntervalMs,
          onJob: (job) => setPhase({ kind: 'running', job, purpose: 'summary' }),
        });
        if (!result) {
          setPhase({ kind: 'idle' });
          setNotice('notice.notAnalysed');
          return;
        }
        showSummary(result);
      } catch (error) {
        if (isAbortError(error)) return;
        setPhase({ kind: 'failed', job: error instanceof JobFailedError ? error.job : null, purpose: 'summary', error });
      }
    },
    [beginFlow, pollIntervalMs, showSummary],
  );

  /** POST /analyze, poll the job, then load the summary. */
  const runAnalyze = useCallback(
    async (request: AnalyzeRequest) => {
      const signal = beginFlow();
      lastAction.current = () => void runAnalyze(request);
      setNotice(null);
      setSwitching(null);
      setSummary(null);
      setAnnouncement('');
      setPhase({ kind: 'submitting' });
      let purpose: Purpose = 'analyze';
      let job: JobStatus | null = null;
      try {
        job = await api.analyze(request, signal);
        const videoId = job.video_id;
        writeUrlState({ videoId, lang: request.language });
        purpose = job.job_type === 'summary' ? 'summary' : 'analyze';
        if (job.status !== 'completed' && job.status !== 'failed') {
          setPhase({ kind: 'running', job, purpose });
          if (!job.job_id) throw new ApiError(500, 'bad_response', '');
          const runningPurpose = purpose;
          job = await pollJob(job.job_id, {
            signal,
            intervalMs: pollIntervalMs,
            onUpdate: (update) => setPhase({ kind: 'running', job: update, purpose: runningPurpose }),
          });
        }
        if (job.status === 'failed') {
          setPhase({ kind: 'failed', job, purpose, error: new JobFailedError(job) });
          return;
        }
        setPhase({ kind: 'loading' });
        const result = await loadOrGenerateSummary(videoId, request.language, {
          signal,
          pollIntervalMs,
          onJob: (update) => setPhase({ kind: 'running', job: update, purpose: 'summary' }),
        });
        if (!result) throw new ApiError(404, 'not_found', '');
        showSummary(result);
      } catch (error) {
        if (isAbortError(error)) return;
        const failedJob = error instanceof JobFailedError ? error.job : job?.status === 'failed' ? job : null;
        setPhase({ kind: 'failed', job: failedJob, purpose, error });
      }
    },
    [beginFlow, pollIntervalMs, showSummary],
  );

  /** Report output-language switcher: fetch or generate the summary in another language. */
  const switchLanguage = useCallback(
    async (language: ReportLanguage, pushHistory = true) => {
      const current = summaryRef.current;
      if (!current) return;
      if (current.language === language) {
        setSwitching(null);
        return;
      }
      const videoId = current.report.video.id;
      const signal = beginFlow();
      setSwitching({ target: language, job: null, error: null });
      try {
        const result = await loadOrGenerateSummary(videoId, language, {
          signal,
          pollIntervalMs,
          onJob: (job) => setSwitching({ target: language, job, error: null }),
        });
        if (!result) throw new ApiError(404, 'not_found', '');
        setSummary(result);
        setSwitching(null);
        setFormLang(language);
        writeUrlState({ videoId, lang: result.language }, !pushHistory);
      } catch (error) {
        if (isAbortError(error)) return;
        setSwitching({ target: language, job: null, error });
      }
    },
    [beginFlow, pollIntervalMs],
  );

  // Public config and sample videos (both optional for the UI to work).
  useEffect(() => {
    const controller = new AbortController();
    api
      .config(controller.signal)
      .then(setConfig)
      .catch(() => undefined);
    api
      .samples(controller.signal)
      .then((list) => setSamples(Array.isArray(list) ? list : []))
      .catch(() => undefined);
    return () => controller.abort();
  }, []);

  // A shared link or reload with ?v= reopens the report.
  useEffect(() => {
    const { videoId, lang } = initial.current;
    if (videoId) void openVideo(videoId, lang);
    return () => flow.current?.abort();
  }, [openVideo]);

  // Back / forward navigation between reports and languages.
  useEffect(() => {
    const onPopState = () => {
      const state = readUrlState();
      const current = summaryRef.current;
      if (!state.videoId) {
        flow.current?.abort();
        setSummary(null);
        setSwitching(null);
        setPhase({ kind: 'idle' });
        return;
      }
      setFormLang(state.lang);
      if (current && current.report.video.id === state.videoId && state.lang !== 'auto') {
        void switchLanguage(state.lang, false);
      } else {
        void openVideo(state.videoId, state.lang);
      }
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, [openVideo, switchLanguage]);

  const busy = phase.kind === 'submitting' || phase.kind === 'loading' || phase.kind === 'running';
  const reportBusy = busy || (switching !== null && switching.error === null);

  const refresh = () => {
    if (!summary) return;
    const hint = confirmedProductHint(summary.report);
    setFormUrl(summary.report.video.id);
    void runAnalyze({
      url: summary.report.video.id,
      language: summary.language,
      refresh: true,
      ...(hint ? { product_hint: hint } : {}),
    });
  };

  const confirmProduct = (productHint: string) => {
    if (!summary) return;
    void runAnalyze({ url: summary.report.video.id, language: summary.language, refresh: false, product_hint: productHint });
  };

  const isSample = summary ? samples.some((s) => s.video_id === summary.report.video.id) : false;

  return (
    <>
      <a className="skip-link" href="#main">
        {t('app.skip')}
      </a>
      <Header />
      <main id="main" className="container main" tabIndex={-1}>
        <AnalyzeForm
          url={formUrl}
          language={formLang}
          onUrlChange={setFormUrl}
          onLanguageChange={setFormLang}
          onAnalyze={(request) => void runAnalyze(request)}
          config={config}
          samples={samples}
          busy={busy}
        />

        {notice && (
          <p className="banner banner--info" role="status">
            <Icon name="info" size={16} /> {t(notice)}
          </p>
        )}
        {phase.kind === 'submitting' && <StatusLine text={t('progress.submitting')} />}
        {phase.kind === 'loading' && <StatusLine text={t('progress.loading')} />}
        {phase.kind === 'running' && <JobProgress job={phase.job} purpose={phase.purpose} />}
        {phase.kind === 'failed' && (
          <JobProgress
            job={phase.job}
            purpose={phase.purpose}
            errorText={describeError(phase.error, i18n)}
            onRetry={() => lastAction.current?.()}
          />
        )}

        {summary && phase.kind === 'ready' && (
          <ReportView
            summary={summary}
            isSample={isSample}
            busy={reportBusy}
            switching={switching}
            onSwitchLanguage={(language) => void switchLanguage(language)}
            onConfirmProduct={confirmProduct}
            onRefresh={refresh}
            maxQuestionLength={config?.max_question_length}
          />
        )}
      </main>
      <footer className="site-footer">
        <div className="container">
          <p>{t('app.footer')}</p>
        </div>
      </footer>
      <div className="sr-only" role="status" aria-live="polite">
        {announcement}
      </div>
    </>
  );
}
