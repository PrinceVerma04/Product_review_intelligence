import type { I18n } from '../i18n';
import { ApiError, JobFailedError } from '../lib/api';

/**
 * User-facing text for any error: the backend's `error.message` when there is one, a localised
 * fallback otherwise. Raw payloads and stack traces are never shown.
 */
export function describeError(error: unknown, i18n: Pick<I18n, 't'>): string {
  const { t } = i18n;
  if (error instanceof JobFailedError) return error.job.error?.message || t('error.jobFailed');
  if (error instanceof ApiError) {
    if (error.code === 'network_error') return t('error.network');
    if (error.status === 429) return t('error.rateLimited');
    if (error.message) return error.message;
    return t('error.generic');
  }
  return t('error.generic');
}

export function isRateLimited(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 429 || error.code === 'rate_limited');
}
