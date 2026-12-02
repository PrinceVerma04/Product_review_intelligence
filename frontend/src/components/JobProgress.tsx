import { useId } from 'react';
import { useI18n } from '../i18n';
import type { JobStatus, StageState } from '../types/api';
import { Icon, type IconName } from './Icon';

const STATE_ICON: Record<StageState, IconName> = {
  done: 'check',
  active: 'spinner',
  pending: 'circle',
  failed: 'close',
};

interface Props {
  job: JobStatus | null;
  /** `analyze` for a full analysis, `summary` for generating a report language. */
  purpose: 'analyze' | 'summary';
  /** Error text when the job (or the request) failed. */
  errorText?: string | null;
  onRetry?: () => void;
}

/** Stage checklist with a progress bar and failure message. */
export function JobProgress({ job, purpose, errorText, onRetry }: Props) {
  const { t, code, locale } = useI18n();
  const headingId = useId();
  const failed = Boolean(errorText) || job?.status === 'failed';
  const progress = Math.max(0, Math.min(1, job?.progress ?? 0));
  const percent = Math.round(progress * 100);
  const stages = job?.stages ?? [];
  const visibleStages = purpose === 'summary' ? stages.filter((s) => s.key === 'generate_summary' || s.key === 'complete') : stages;
  const title = failed ? t('progress.failed') : purpose === 'summary' ? t('progress.summary') : t('progress.analyze');
  const message = errorText ?? job?.error?.message ?? (failed ? t('error.jobFailed') : null);

  return (
    <section
      className={failed ? 'card progress progress--failed' : 'card progress'}
      aria-labelledby={headingId}
      aria-busy={!failed}
    >
      <h2 id={headingId} className="section-title">
        {failed ? <Icon name="alert" /> : <Icon name="spinner" />} {title}
      </h2>

      {!failed && (
        <div
          className="progress-bar"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
          aria-valuetext={t('progress.percent', { n: new Intl.NumberFormat(locale).format(percent) })}
          aria-label={title}
        >
          <span className="progress-fill" style={{ width: `${percent}%` }} />
        </div>
      )}
      {!failed && (
        <p className="muted small" aria-live="polite">
          {t('progress.percent', { n: new Intl.NumberFormat(locale).format(percent) })}
          {job?.stage ? ` · ${code('stage', job.stage, job.stage_label ?? undefined)}` : ''}
        </p>
      )}

      {message && failed && (
        <p className="banner banner--error" role="alert">
          {message}
        </p>
      )}

      {visibleStages.length > 0 && (
        <ol className="stages">
          {visibleStages.map((stage) => (
            <li key={stage.key} className={`stage stage--${stage.state}`}>
              <span className="stage-icon">
                <Icon name={STATE_ICON[stage.state] ?? 'circle'} size={16} />
              </span>
              <span className="stage-label">{code('stage', stage.key, stage.label)}</span>
              <span className="stage-state">{code('stageState', stage.state)}</span>
            </li>
          ))}
        </ol>
      )}

      {job && job.warnings.length > 0 && (
        <div className="warnings">
          <p className="sub-title">{t('progress.warnings')}</p>
          <ul className="plain-list">
            {job.warnings.map((w) => (
              <li key={w}>
                <Icon name="info" size={14} /> {w}
              </li>
            ))}
          </ul>
        </div>
      )}

      {failed && onRetry && (
        <button type="button" className="btn btn-secondary" onClick={onRetry}>
          <Icon name="refresh" /> {t('progress.retry')}
        </button>
      )}
    </section>
  );
}
