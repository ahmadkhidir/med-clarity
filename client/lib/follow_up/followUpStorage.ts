/**
 * Per-consultation emergency-card dismissal memory for FEAT-009. Only the dismissed
 * emergency Message identifier is kept so the compact bar survives reload without storing any
 * question, answer, quote, or transcript content in browser storage; it is cleared when the
 * consultation expires, is revoked, or is deleted.
 */

export const EMERGENCY_DISMISSED_STORAGE_KEY = 'medclarity.emergencyDismissed';

export type FollowUpStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

function defaultStorage(): FollowUpStorage | null {
  try {
    return globalThis.sessionStorage ?? null;
  } catch {
    return null;
  }
}

function readMap(storage: FollowUpStorage): Record<string, string> {
  try {
    const raw = storage.getItem(EMERGENCY_DISMISSED_STORAGE_KEY);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) return {};
    const result: Record<string, string> = {};
    for (const [key, value] of Object.entries(parsed)) {
      if (key.length > 0 && typeof value === 'string' && value.length > 0) {
        result[key] = value;
      }
    }
    return result;
  } catch {
    return {};
  }
}

export function loadDismissedEmergencyId(
  consultationId: string,
  storage: FollowUpStorage | null = defaultStorage(),
): string | null {
  if (!storage || !consultationId) return null;
  const map = readMap(storage);
  return map[consultationId] ?? null;
}

export function saveDismissedEmergencyId(
  consultationId: string,
  messageId: string,
  storage: FollowUpStorage | null = defaultStorage(),
): void {
  if (!storage || !consultationId || !messageId) return;
  try {
    const map = readMap(storage);
    map[consultationId] = messageId;
    storage.setItem(EMERGENCY_DISMISSED_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // A full or blocked storage must never break the emergency card.
  }
}

export function clearDismissedEmergencyId(
  consultationId: string,
  storage: FollowUpStorage | null = defaultStorage(),
): void {
  if (!storage || !consultationId) return;
  try {
    const map = readMap(storage);
    if (!(consultationId in map)) return;
    delete map[consultationId];
    if (Object.keys(map).length === 0) {
      storage.removeItem(EMERGENCY_DISMISSED_STORAGE_KEY);
    } else {
      storage.setItem(EMERGENCY_DISMISSED_STORAGE_KEY, JSON.stringify(map));
    }
  } catch {
    // Clearing is best effort; the consultation lifecycle states still hide the card.
  }
}
