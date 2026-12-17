import type { Metadata } from 'next';
import { HistoryScreen } from '@/components/history/HistoryScreen';

export const metadata: Metadata = {
  title: 'History',
};

/** History route `/consultations` (screen 05-history, FEAT-011, C-005, C-007). */
export default function HistoryPage() {
  return <HistoryScreen />;
}