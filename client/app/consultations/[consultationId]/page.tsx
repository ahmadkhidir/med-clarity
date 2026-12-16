import type { Metadata } from 'next';
import { ConsultationChatScreen } from '@/components/consultation-chat/ConsultationChatScreen';

export const metadata: Metadata = {
  title: 'Consultation',
};

/** Consultation Chat route `/consultations/:consultationId` (screen 04-consultation-chat, FEAT-003-FEAT-005). */
export default async function ConsultationChatPage({
  params,
}: {
  params: Promise<{ consultationId: string }>;
}) {
  const { consultationId } = await params;
  return <ConsultationChatScreen consultationId={consultationId} />;
}
