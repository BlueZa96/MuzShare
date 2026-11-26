import { useEffect, useState } from 'react';
import { IconButton, PageHeader, Empty } from '../components/ui';
import { listen, type ListenTrack } from '../lib/listen';
import { deleteSavedTrack, listSavedTracks, type OfflineTrack } from '../lib/offline';
import { useSession } from '../lib/session';
import { attempt } from '../lib/ui';

export function OfflinePage() {
  const { me } = useSession();
  const [tracks, setTracks] = useState<OfflineTrack[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const refresh = () => listSavedTracks(me.id).then(setTracks).catch(() => setError(true)).finally(() => setLoading(false));
  useEffect(() => { void refresh(); }, [me.id]);
  const queue: ListenTrack[] = tracks.map((item) => item.track);
  return (
    <div>
      <PageHeader title="На устройстве" back="/library" />
      {loading ? <p className="px-4 text-muted">Загрузка…</p> : error ? (
        <p className="px-4 text-danger">Не удалось открыть сохранённую музыку.</p>
      ) : tracks.length === 0 ? (
        <Empty icon="download" title="Здесь пока пусто" text="Сохраните трек на устройстве из полного плеера." />
      ) : (
        <ul className="mx-4">
          {tracks.map((item) => (
            <li key={item.key} className="flex items-center gap-2 border-b border-line py-2">
              <button type="button" className="min-w-0 flex-1 py-2 text-left" onClick={() => listen(item.track, queue, 'offline')}>
                <span className="block truncate font-medium">{item.track.title}</span>
                <span className="block truncate text-sm text-muted">{item.track.artist} · {Math.round(item.audio.size / 1048576 * 10) / 10} МБ</span>
              </button>
              <IconButton icon="trash" label={`Удалить с устройства: ${item.track.title}`} onClick={() => void (async () => {
                await attempt(async () => { await deleteSavedTrack(me.id, item.track.ref); return true; });
                await refresh();
              })()} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
