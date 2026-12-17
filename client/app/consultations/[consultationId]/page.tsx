import type { Metadata } from 'next';
import { ConsultationChatScreen } from '@/components/consultation-chat/ConsultationChatScreen';

export const metadata: Metadata = {
  title: 'Consultation',
};

/**
 * Consultation Chat route `/consultations/:consultationId` (screen 04-consultation-chat).
 * A `?from=history` arrival restores the consultation through same-session authorization
 * when the original tab token is gone (FEAT-011, C-006).
 */
export default async function ConsultationChatPage({
  params,
  searchParams,
}: {
  params: Promise<{ consultationId: string }>;
  searchParams: Promise<{ from?: string | string[] }>;
}) {
  const { consultationId } = await params;
  const { from } = await searchParams;
  return (
    <ConsultationChatScreen
      consultationId={consultationId}
      restoreViaSession={from === 'history'}
    />
  );
}