import type { Metadata } from 'next';
import { RecordScreen } from '@/components/record/RecordScreen';

export const metadata: Metadata = {
  title: 'Record',
};

/** Record route `/consultations/new/record` (screen 03-record, FEAT-002). */
export default function RecordPage() {
  return <RecordScreen />;
}
