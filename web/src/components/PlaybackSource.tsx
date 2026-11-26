import type { ListenOut } from '../api/types';
import { providerLabel } from '../lib/format';
import { Icon } from './Icon';

export function PlaybackSource({ info }: { info: ListenOut | null }) {
  if (!info) return null;
  const label = info.kind === 'library'
    ? 'С сервера'
    : info.kind === 'preview'
      ? 'Превью из интернета'
      : `Из интернета · ${providerLabel(info.provider)}`;
  return (
    <span className="inline-flex min-w-0 items-center gap-1" title={label} aria-label={label}>
      <Icon name={info.kind === 'library' ? 'server' : 'radio'} size={14} className="shrink-0" />
      <span className="truncate">{label}</span>
    </span>
  );
}
