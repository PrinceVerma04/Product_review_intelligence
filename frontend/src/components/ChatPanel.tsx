import { Fragment, useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { useI18n, type MessageKey } from '../i18n';
import { api, isAbortError } from '../lib/api';
import { htmlLang } from '../lib/format';
import type { ChatResponse } from '../types/api';
import { EvidenceChips } from './EvidenceChips';
import { useEvidence } from './evidenceContext';
import { describeError, isRateLimited } from './errors';
import { Icon } from './Icon';

const SUGGESTIONS: MessageKey[] = ['chat.s1', 'chat.s2', 'chat.s3', 'chat.s4', 'chat.s5', 'chat.s6', 'chat.s7'];
const CITATION_RE = /(\[[TCD]\d{1,4}(?:\s*,\s*[TCD]\d{1,4})*\])/g;
const CITATION_EXACT = /^\[[TCD]\d{1,4}(?:\s*,\s*[TCD]\d{1,4})*\]$/;

type Message =
  | { id: number; role: 'user'; text: string }
  | { id: number; role: 'assistant'; question: string; response: ChatResponse }
  | { id: number; role: 'error'; error: unknown };

/** Plain-text answer: newlines are kept (CSS pre-wrap) and `[C3]` citations become evidence chips. */
function AnswerText({ text, lang }: { text: string; lang?: string }) {
  const parts = text.split(CITATION_RE);
  return (
    <p className="msg-text" lang={lang}>
      {parts.map((part, index) =>
        CITATION_EXACT.test(part) ? (
          <EvidenceChips
            key={index}
            ids={part.slice(1, -1).split(',').map((s) => s.trim())}
            title={part}
            max={6}
            className="chips--inline"
          />
        ) : (
          <Fragment key={index}>{part}</Fragment>
        ),
      )}
    </p>
  );
}

interface Props {
  videoId: string;
  maxLength?: number;
}

export function ChatPanel({ videoId, maxLength = 500 }: Props) {
  const i18n = useI18n();
  const { t } = i18n;
  const { open, remember } = useEvidence();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);
  const controller = useRef<AbortController | null>(null);
  const nextId = useRef(1);
  const inputId = useId();
  const counterId = useId();

  useEffect(() => () => controller.current?.abort(), []);

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, sending]);

  const push = (message: Message) => setMessages((prev) => [...prev, message]);

  const ask = async (raw: string) => {
    const question = raw.trim();
    if (!question || sending || question.length > maxLength) return;
    setInput('');
    push({ id: nextId.current++, role: 'user', text: question });
    setSending(true);
    const ctrl = new AbortController();
    controller.current = ctrl;
    try {
      // `auto`: the backend answers in the language of the question (English, Hindi or Hinglish).
      const response = await api.chat(videoId, question, 'auto', ctrl.signal);
      remember(response.evidence ?? []);
      push({ id: nextId.current++, role: 'assistant', question, response });
    } catch (error) {
      if (isAbortError(error)) return;
      push({ id: nextId.current++, role: 'error', error });
    } finally {
      if (controller.current === ctrl) setSending(false);
    }
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    void ask(input);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void ask(input);
    }
  };

  return (
    <section className="card chat" aria-labelledby="sec-chat">
      <h2 id="sec-chat" className="section-title">
        <Icon name="comment" size={16} /> {t('section.chat')}
      </h2>
      <p className="muted small">{t('chat.intro')}</p>

      <div className="suggestions" role="group" aria-label={t('chat.suggestions')}>
        {SUGGESTIONS.map((key) => (
          <button
            key={key}
            type="button"
            className="suggestion"
            disabled={sending}
            lang={key === 'chat.s7' ? 'hi-Latn' : undefined}
            onClick={() => void ask(t(key))}
          >
            {t(key)}
          </button>
        ))}
      </div>

      <div className="chat-log" ref={logRef} role="log" aria-live="polite" aria-label={t('chat.messages')} tabIndex={0}>
        {messages.length === 0 && !sending && <p className="muted small">{t('chat.empty')}</p>}
        {messages.map((message) => {
          if (message.role === 'user') {
            return (
              <div key={message.id} className="msg msg--user">
                <p className="msg-who">{t('chat.you')}</p>
                <p className="msg-text">{message.text}</p>
              </div>
            );
          }
          if (message.role === 'error') {
            const limited = isRateLimited(message.error);
            return (
              <div key={message.id} className="msg msg--error" role="alert">
                <p className="msg-text">
                  <Icon name={limited ? 'clock' : 'alert'} /> {limited ? t('chat.rateLimited') : describeError(message.error, i18n)}
                </p>
              </div>
            );
          }
          const { response, question } = message;
          const evidence = response.evidence ?? [];
          const lang = htmlLang(response.language);
          return (
            <div
              key={message.id}
              className={response.insufficient_evidence ? 'msg msg--assistant msg--insufficient' : 'msg msg--assistant'}
            >
              <p className="msg-who">
                {t('chat.answer')}
                {response.insufficient_evidence && (
                  <span className="badge badge--tag badge--tone-warn">
                    <Icon name="alert" size={12} /> {t('chat.insufficient')}
                  </span>
                )}
              </p>
              <AnswerText text={response.answer} lang={lang} />
              {evidence.length > 0 && (
                <button
                  type="button"
                  className="btn btn-quiet btn-sm"
                  onClick={() =>
                    open({
                      title: t('chat.evidenceTitle', { q: question }),
                      groups: [{ key: 'chat', ids: evidence.map((e) => e.key) }],
                      items: evidence,
                    })
                  }
                >
                  {t('chat.evidence', { n: evidence.length })}
                </button>
              )}
            </div>
          );
        })}
        {sending && (
          <p className="chat-pending" role="status">
            <Icon name="spinner" /> {t('chat.sending')}
          </p>
        )}
      </div>

      <form className="chat-form" onSubmit={onSubmit}>
        <label htmlFor={inputId}>{t('chat.label')}</label>
        <div className="chat-input-row">
          <textarea
            id={inputId}
            rows={2}
            value={input}
            maxLength={maxLength}
            placeholder={t('chat.placeholder')}
            aria-describedby={counterId}
            onChange={(e) => setInput(e.target.value.slice(0, maxLength))}
            onKeyDown={onKeyDown}
          />
          <button type="submit" className="btn btn-primary" disabled={sending || !input.trim()}>
            <Icon name="send" /> {t('chat.send')}
          </button>
        </div>
        <p id={counterId} className={input.length >= maxLength ? 'counter counter--max' : 'counter'}>
          {t('chat.counter', { n: input.length, max: maxLength })}
          {input.length >= maxLength && <span> · {t('chat.tooLong', { max: maxLength })}</span>}
        </p>
      </form>
    </section>
  );
}
