import type {
  AnalyzeRequest,
  ApiErrorBody,
  ChatResponse,
  CommentsPage,
  CommentsQuery,
  EvidenceResponse,
  JobStatus,
  OutputLanguage,
  PublicConfig,
  SampleVideo,
  SummaryResponse,
} from '../types/api';

export const API_BASE = '/api';

/**
 * Error raised for every failed API call. `message` is the backend's user-safe message
 * (`{"error": {"code", "message"}}`); network failures use the code `network_error`.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

/** A background job finished with `status: "failed"`. */
export class JobFailedError extends Error {
  readonly job: JobStatus;

  constructor(job: JobStatus) {
    super(job.error?.message ?? '');
    this.name = 'JobFailedError';
    this.job = job;
  }
}

export function isAbortError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === 'AbortError') ||
    (error instanceof Error && error.name === 'AbortError')
  );
}

function abortError(): DOMException {
  return new DOMException('The operation was aborted.', 'AbortError');
}

function isErrorBody(value: unknown): value is ApiErrorBody {
  if (typeof value !== 'object' || value === null || !('error' in value)) return false;
  const inner = (value as { error: unknown }).error;
  return (
    typeof inner === 'object' &&
    inner !== null &&
    typeof (inner as { message?: unknown }).message === 'string'
  );
}

interface RequestOptions {
  method?: 'GET' | 'POST';
  body?: unknown;
  signal?: AbortSignal;
}

export interface ApiResult<T> {
  data: T;
  status: number;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<ApiResult<T>> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  const init: RequestInit = { method: options.method ?? 'GET', headers, signal: options.signal };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(options.body);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, init);
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw new ApiError(0, 'network_error', '');
  }

  let payload: unknown = null;
  const text = await response.text();
  if (text) {
    try {
      payload = JSON.parse(text) as unknown;
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    if (isErrorBody(payload)) {
      throw new ApiError(response.status, payload.error.code || 'http_error', payload.error.message);
    }
    throw new ApiError(response.status, response.status === 429 ? 'rate_limited' : 'http_error', '');
  }
  if (payload === null) {
    throw new ApiError(response.status, 'bad_response', '');
  }
  return { data: payload as T, status: response.status };
}

const enc = encodeURIComponent;

export const api = {
  config(signal?: AbortSignal) {
    return request<PublicConfig>('/config', { signal }).then((r) => r.data);
  },
  samples(signal?: AbortSignal) {
    return request<SampleVideo[]>('/samples', { signal }).then((r) => r.data);
  },
  analyze(body: AnalyzeRequest, signal?: AbortSignal) {
    return request<JobStatus>('/analyze', { method: 'POST', body, signal }).then((r) => r.data);
  },
  job(jobId: string, signal?: AbortSignal) {
    return request<JobStatus>(`/jobs/${enc(jobId)}`, { signal }).then((r) => r.data);
  },
  summary(videoId: string, language: OutputLanguage, signal?: AbortSignal) {
    return request<SummaryResponse>(`/videos/${enc(videoId)}/summary?language=${enc(language)}`, {
      signal,
    }).then((r) => r.data);
  },
  requestSummary(videoId: string, language: OutputLanguage, signal?: AbortSignal) {
    return request<JobStatus>(`/videos/${enc(videoId)}/summary`, {
      method: 'POST',
      body: { language },
      signal,
    }).then((r) => r.data);
  },
  chat(videoId: string, question: string, language: OutputLanguage, signal?: AbortSignal) {
    return request<ChatResponse>(`/videos/${enc(videoId)}/chat`, {
      method: 'POST',
      body: { question, language },
      signal,
    }).then((r) => r.data);
  },
  evidence(videoId: string, keys: string[], analysisId?: string, signal?: AbortSignal) {
    const params = new URLSearchParams({ keys: keys.join(',') });
    if (analysisId) params.set('analysis_id', analysisId);
    return request<EvidenceResponse>(`/videos/${enc(videoId)}/evidence?${params.toString()}`, {
      signal,
    }).then((r) => r.data);
  },
  comments(videoId: string, query: CommentsQuery = {}, signal?: AbortSignal) {
    const params = new URLSearchParams();
    if (query.aspect) params.set('aspect', query.aspect);
    if (query.sentiment) params.set('sentiment', query.sentiment);
    if (query.sort) params.set('sort', query.sort);
    if (query.limit !== undefined) params.set('limit', String(query.limit));
    if (query.offset !== undefined) params.set('offset', String(query.offset));
    if (query.analysisId) params.set('analysis_id', query.analysisId);
    const qs = params.toString();
    return request<CommentsPage>(`/videos/${enc(videoId)}/comments${qs ? `?${qs}` : ''}`, {
      signal,
    }).then((r) => r.data);
  },
};

export function summaryMarkdownUrl(videoId: string, language: OutputLanguage): string {
  return `${API_BASE}/videos/${enc(videoId)}/summary.md?language=${enc(language)}`;
}

export function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(abortError());
      return;
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    function onAbort() {
      clearTimeout(timer);
      reject(abortError());
    }
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

export const DEFAULT_POLL_INTERVAL_MS = 1200;

export interface PollOptions {
  signal?: AbortSignal;
  intervalMs?: number;
  onUpdate?: (job: JobStatus) => void;
  /** Consecutive network failures tolerated before giving up. */
  maxNetworkRetries?: number;
}

/**
 * Poll `GET /jobs/{id}` until the job is `completed` or `failed` and return the final status.
 * Aborting the signal stops polling and rejects with an AbortError.
 */
export async function pollJob(jobId: string, options: PollOptions = {}): Promise<JobStatus> {
  const { signal, intervalMs = DEFAULT_POLL_INTERVAL_MS, onUpdate, maxNetworkRetries = 3 } = options;
  let failures = 0;
  for (;;) {
    await sleep(intervalMs, signal);
    let job: JobStatus;
    try {
      job = await api.job(jobId, signal);
      failures = 0;
    } catch (error) {
      if (error instanceof ApiError && error.code === 'network_error' && failures < maxNetworkRetries) {
        failures += 1;
        continue;
      }
      throw error;
    }
    onUpdate?.(job);
    if (job.status === 'completed' || job.status === 'failed') return job;
  }
}

export interface LoadSummaryOptions {
  signal?: AbortSignal;
  pollIntervalMs?: number;
  /** Called with the summary-generation job while it runs. */
  onJob?: (job: JobStatus) => void;
}

/**
 * Fetch the summary in `language`; when there is none yet (404) ask the backend to generate it,
 * poll the job and fetch again. Resolves to `null` when the video has never been analysed.
 */
export async function loadOrGenerateSummary(
  videoId: string,
  language: OutputLanguage,
  options: LoadSummaryOptions = {},
): Promise<SummaryResponse | null> {
  const { signal, pollIntervalMs, onJob } = options;
  try {
    return await api.summary(videoId, language, signal);
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 404)) throw error;
  }

  let job: JobStatus;
  try {
    job = await api.requestSummary(videoId, language, signal);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
  if (job.status !== 'completed' && job.status !== 'failed') {
    onJob?.(job);
    if (!job.job_id) throw new ApiError(500, 'bad_response', '');
    job = await pollJob(job.job_id, { signal, intervalMs: pollIntervalMs, onUpdate: onJob });
  }
  if (job.status === 'failed') throw new JobFailedError(job);
  return api.summary(videoId, language, signal);
}
