import type { ListenTrack } from './listen';
import { listenStreamUrl } from '../api/client';

export interface OfflineTrack {
  key: string;
  account: number;
  track: ListenTrack;
  audio: Blob;
  savedAt: number;
}

const DB = 'homemusic-offline';
const STORE = 'tracks';

function database(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE, { keyPath: 'key' });
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

const keyFor = (account: number, ref: string) => JSON.stringify([account, ref]);

async function transaction<T>(mode: IDBTransactionMode, action: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await database();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      const request = action(tx.objectStore(STORE));
      tx.oncomplete = () => resolve(request.result);
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

export async function savedTrack(account: number, ref: string): Promise<OfflineTrack | undefined> {
  return transaction('readonly', (store) => store.get(keyFor(account, ref)));
}

export async function listSavedTracks(account: number): Promise<OfflineTrack[]> {
  const tracks = await transaction<OfflineTrack[]>('readonly', (store) => store.getAll());
  return tracks.filter((item) => item.account === account).sort((a, b) => b.savedAt - a.savedAt);
}

export async function deleteSavedTrack(account: number, ref: string): Promise<void> {
  await transaction('readwrite', (store) => store.delete(keyFor(account, ref)));
}

export async function saveTrack(account: number, track: ListenTrack): Promise<void> {
  const separator = listenStreamUrl(track.ref).includes('?') ? '&' : '?';
  const response = await fetch(`${listenStreamUrl(track.ref)}${separator}full=true`, { credentials: 'include' });
  if (!response.ok) throw new Error('Не удалось скачать полную версию с сервера');
  if (response.headers.get('X-HomeMusic-Listen-Kind') === 'preview') throw new Error('Доступно только превью');
  const audio = await response.blob();
  if (!audio.size || (audio.type && !audio.type.startsWith('audio/') && audio.type !== 'application/octet-stream')) {
    throw new Error('Сервер не вернул аудиофайл');
  }
  await transaction('readwrite', (store) => store.put({ key: keyFor(account, track.ref), account, track, audio, savedAt: Date.now() }));
  await navigator.storage?.persist?.().catch(() => false);
}
