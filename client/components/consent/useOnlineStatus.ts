'use client';

import { useEffect, useState } from 'react';

/**
 * Tracks browser connectivity via the `online`/`offline` events. Starts optimistic on the
 * server and syncs in an effect so SSR output stays deterministic.
 */
export function useOnlineStatus(): boolean {
  const [isOnline, setIsOnline] = useState(true);

  useEffect(() => {
    const sync = () => setIsOnline(navigator.onLine !== false);
    sync();
    window.addEventListener('online', sync);
    window.addEventListener('offline', sync);
    return () => {
      window.removeEventListener('online', sync);
      window.removeEventListener('offline', sync);
    };
  }, []);

  return isOnline;
}
