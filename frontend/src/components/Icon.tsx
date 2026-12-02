import type { ReactElement } from 'react';

export type IconName =
  | 'play'
  | 'comment'
  | 'doc'
  | 'external'
  | 'thumb'
  | 'check'
  | 'close'
  | 'circle'
  | 'spinner'
  | 'alert'
  | 'info'
  | 'download'
  | 'refresh'
  | 'send'
  | 'clock'
  | 'reply';

const PATHS: Record<IconName, ReactElement> = {
  play: <path d="M7 4.5v15l12.5-7.5z" />,
  comment: <path d="M20 15.5a2 2 0 0 1-2 2H8l-4 3.5V5.5a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2z" />,
  doc: (
    <>
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
      <path d="M14 3v5h5M9 13h6M9 17h4" />
    </>
  ),
  external: (
    <>
      <path d="M18 13.5V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h5.5" />
      <path d="M15 3h6v6M10 14 21 3" />
    </>
  ),
  thumb: (
    <>
      <path d="M7 21V10" />
      <path d="M7 10l4-7a2.5 2.5 0 0 1 3 2.5V9h5a2 2 0 0 1 2 2.3l-1.3 8A2 2 0 0 1 17.7 21H4a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1z" />
    </>
  ),
  check: <path d="M20 6 9 17l-5-5" />,
  close: <path d="M18 6 6 18M6 6l12 12" />,
  circle: <circle cx="12" cy="12" r="8" />,
  spinner: <path d="M21 12a9 9 0 1 1-6.2-8.56" />,
  alert: (
    <>
      <path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />
      <path d="M12 9v4M12 17h.01" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9.5" />
      <path d="M12 16v-4.5M12 8h.01" />
    </>
  ),
  download: <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3" />,
  refresh: <path d="M21 4v6h-6M20.5 15a9 9 0 1 1-2.1-9.4L21 10" />,
  send: <path d="M22 2 11 13M22 2l-7 20-4-9-9-4z" />,
  clock: (
    <>
      <circle cx="12" cy="12" r="9.5" />
      <path d="M12 7v5l3.5 2" />
    </>
  ),
  reply: <path d="M9 14 4 9l5-5M4 9h10.5A5.5 5.5 0 0 1 20 14.5V20" />,
};

export function Icon({ name, size = 16, className }: { name: IconName; size?: number; className?: string }) {
  return (
    <svg
      className={`icon${className ? ` ${className}` : ''}${name === 'spinner' ? ' icon--spin' : ''}`}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill={name === 'play' ? 'currentColor' : 'none'}
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {PATHS[name]}
    </svg>
  );
}
