import type { Metadata } from 'next';
import { SettingsScreen } from '@/components/settings/SettingsScreen';

export const metadata: Metadata = {
  title: 'Settings',
};

/**
 * Settings route `/settings` (screen 06-settings, FEAT-012, C-002, C-003).
 * An explicit `?consultationId=` names the consultation context for Back and
 * Revoke; without it the screen resolves the current tab chat context.
 */
export default async function SettingsPage({
  searchParams,
}: {
  searchParams: Promise<{ consultationId?: string | string[] }>;
}) {
  const { consultationId } = await searchParams;
  const resolved = Array.isArray(consultationId) ? consultationId[0] : consultationId;
  return <SettingsScreen consultationId={resolved ?? null} />;
}
