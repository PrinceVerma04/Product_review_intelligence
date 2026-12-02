import { useId } from 'react';
import { useI18n } from '../i18n';
import { REPORT_LANGUAGES, type JobStatus, type ReportLanguage, type SummaryResponse } from '../types/api';
import { AspectTable } from './AspectTable';
import { ChatPanel } from './ChatPanel';
import { CommentsExplorer } from './CommentsExplorer';
import { ComparisonTable } from './ComparisonTable';
import { Conflicts } from './Conflicts';
import { describeError } from './errors';
import { EvidenceProvider } from './EvidenceProvider';
import { Icon } from './Icon';
import { ProductCard } from './ProductCard';
import { ProductInfo } from './ProductInfo';
import { ReportFooter } from './ReportFooter';
import { CommonExperiences, Limitations, Perspectives, ProsCons, QuickSummary } from './ReportSections';
import { StatsRow } from './StatsRow';
import { TranscriptMoments } from './TranscriptMoments';
import { UsefulComments } from './UsefulComments';

export interface LanguageSwitchState {
  target: ReportLanguage;
  job: JobStatus | null;
  error: unknown;
}

interface Props {
  summary: SummaryResponse;
  isSample: boolean;
  busy: boolean;
  switching: LanguageSwitchState | null;
  onSwitchLanguage: (language: ReportLanguage) => void;
  onConfirmProduct: (productHint: string) => void;
  onRefresh: () => void;
  maxQuestionLength?: number;
}

function LanguageSwitcher({
  current,
  switching,
  onSwitch,
}: {
  current: ReportLanguage;
  switching: LanguageSwitchState | null;
  onSwitch: (language: ReportLanguage) => void;
}) {
  const i18n = useI18n();
  const { t, code } = i18n;
  const labelId = useId();
  const pending = switching && switching.error === null ? switching : null;
  const percent = Math.round(Math.max(0, Math.min(1, pending?.job?.progress ?? 0)) * 100);

  return (
    <div className="lang-switch">
      <span id={labelId} className="lang-switch-label">
        {t('report.language')}
      </span>
      <div className="segmented" role="group" aria-labelledby={labelId}>
        {REPORT_LANGUAGES.map((l) => (
          <button
            key={l}
            type="button"
            className={l === current ? 'seg-btn seg-btn--on' : 'seg-btn'}
            aria-pressed={l === current}
            disabled={pending !== null}
            onClick={() => onSwitch(l)}
          >
            {code('outputLang', l)}
          </button>
        ))}
      </div>
      {pending && (
        <p className="lang-switch-status" role="status">
          <Icon name="spinner" /> {t('report.switching', { lang: code('outputLang', pending.target) })}
          {pending.job ? ` ${t('progress.percent', { n: percent })}` : ''}
        </p>
      )}
      {switching && switching.error !== null && (
        <p className="lang-switch-status lang-switch-status--error" role="alert">
          <Icon name="alert" /> {t('report.switchFailed', { lang: code('outputLang', switching.target) })}{' '}
          {describeError(switching.error, i18n)}
        </p>
      )}
    </div>
  );
}

/** The full report followed by the chat panel. All evidence opens in one shared drawer. */
export function ReportView({
  summary,
  isSample,
  busy,
  switching,
  onSwitchLanguage,
  onConfirmProduct,
  onRefresh,
  maxQuestionLength,
}: Props) {
  const { t } = useI18n();
  const { report } = summary;

  return (
    <EvidenceProvider report={report} analysisId={summary.analysis_id}>
      <div className="report-layout">
        <article className="report" aria-label={t('report.label')}>
          <div className="report-toolbar">
            <LanguageSwitcher current={summary.language} switching={switching} onSwitch={onSwitchLanguage} />
            <p className="muted small id-legend">{t('report.idLegend')}</p>
          </div>

          <ProductCard report={report} isSample={isSample} busy={busy} onConfirmProduct={onConfirmProduct} />
          <StatsRow stats={report.statistics} />
          <QuickSummary claims={report.quick_summary} />
          <ProsCons pros={report.key_positives} cons={report.key_negatives} />
          <AspectTable report={report} />
          {report.comparison && report.comparison.length > 0 && (
            <ComparisonTable rows={report.comparison} products={report.products} reportLanguage={report.language} />
          )}
          <Perspectives reviewer={report.reviewer_perspective} community={report.community_perspective} />
          <CommonExperiences report={report} />
          <Conflicts report={report} />
          <UsefulComments ids={report.useful_comments} />
          <CommentsExplorer report={report} analysisId={summary.analysis_id} />
          <TranscriptMoments
            moments={report.transcript_moments}
            evidence={report.evidence}
            transcriptAvailable={report.statistics.transcript_available}
          />
          <ProductInfo info={report.product_information} video={report.video} />
          <Limitations items={report.limitations} />
          <ReportFooter summary={summary} busy={busy} onRefresh={onRefresh} />
        </article>
        <aside className="chat-column" aria-label={t('section.chat')}>
          <ChatPanel key={summary.analysis_id} videoId={report.video.id} maxLength={maxQuestionLength} />
        </aside>
      </div>
    </EvidenceProvider>
  );
}
