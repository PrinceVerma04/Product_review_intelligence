import { useI18n } from '../i18n';
import { formatTimestamp, htmlLang } from '../lib/format';
import type { Evidence, TranscriptMoment } from '../types/api';
import { AspectTags } from './EvidenceCard';
import { EvidenceChips } from './EvidenceChips';
import { ExternalLink } from './ExternalLink';
import { Section } from './ReportSections';

interface Props {
  moments: TranscriptMoment[];
  evidence: Record<string, Evidence>;
  transcriptAvailable: boolean | null;
}

export function TranscriptMoments({ moments, evidence, transcriptAvailable }: Props) {
  const { t } = useI18n();
  return (
    <Section id="sec-moments" title={t('section.moments')}>
      {moments.length === 0 ? (
        <p className="empty">{transcriptAvailable === false ? t('stats.transcriptUnavailable') : t('empty.moments')}</p>
      ) : (
        <ol className="moments">
          {moments.map((m) => {
            const time = m.timestamp ?? formatTimestamp(m.start_time);
            const lang = htmlLang(evidence[m.evidence_id]?.language);
            return (
              <li key={m.evidence_id} className="moment">
                <div className="moment-head">
                  <ExternalLink
                    href={m.url}
                    icon="play"
                    className="timestamp-link"
                    fallback={<span className="timestamp-link">[{time}]</span>}
                  >
                    [{time}] {t('moments.watch')}
                  </ExternalLink>
                  <EvidenceChips ids={[m.evidence_id]} title={`[${time}]`} />
                </div>
                <p className="moment-text" lang={lang}>
                  {m.text}
                </p>
                <AspectTags aspects={m.aspects ?? []} />
              </li>
            );
          })}
        </ol>
      )}
    </Section>
  );
}
