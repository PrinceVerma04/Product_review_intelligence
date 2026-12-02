import type { ReactNode } from 'react';
import { useI18n } from '../i18n';
import { safeYouTubeUrl } from '../lib/format';
import { Icon, type IconName } from './Icon';

interface Props {
  href: string | null | undefined;
  children: ReactNode;
  className?: string;
  icon?: IconName;
  /** Rendered instead of the link when the URL is not an https://www.youtube.com/ URL. */
  fallback?: ReactNode;
}

/**
 * External link that only renders for https://www.youtube.com/ URLs and always opens in a new
 * tab with `rel="noopener noreferrer"`.
 */
export function ExternalLink({ href, children, className, icon = 'external', fallback = null }: Props) {
  const { t } = useI18n();
  const safe = safeYouTubeUrl(href);
  if (!safe) return <>{fallback}</>;
  return (
    <a className={className ? `ext-link ${className}` : 'ext-link'} href={safe} target="_blank" rel="noopener noreferrer">
      {icon === 'play' && <Icon name="play" size={14} />}
      <span>{children}</span>
      {icon !== 'play' && <Icon name={icon} size={13} />}
      <span className="sr-only"> {t('common.opensNewTab')}</span>
    </a>
  );
}
