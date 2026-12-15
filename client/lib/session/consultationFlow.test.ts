import { describe, expect, it } from 'vitest';
import {
  CONSULTATION_FLOW_STORAGE_KEY,
  clearConsultationFlow,
  loadConsultationFlow,
  saveConsultationFlow,
  type ConsultationFlowStorage,
} from './consultationFlow';

function memoryStorage(): ConsultationFlowStorage & { values: Map<string, string> } {
  const values = new Map<string, string>();
  return {
    values,
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => {
      values.set(key, value);
    },
    removeItem: (key) => {
      values.delete(key);
    },
  };
}

describe('consultation flow storage (C-004, NFR-021)', () => {
  it('stores the consultation id and signed access token and loads them back', () => {
    const storage = memoryStorage();
    saveConsultationFlow({ consultationId: 'consult-1', accessToken: 'signed-token' }, storage);
    expect(loadConsultationFlow(storage)).toEqual({
      consultationId: 'consult-1',
      accessToken: 'signed-token',
    });
    expect(storage.getItem(CONSULTATION_FLOW_STORAGE_KEY)).toContain('signed-token');
  });

  it('clears the flow when leaving to Welcome', () => {
    const storage = memoryStorage();
    saveConsultationFlow({ consultationId: 'consult-1', accessToken: 'signed-token' }, storage);
    clearConsultationFlow(storage);
    expect(loadConsultationFlow(storage)).toBeNull();
  });

  it('rejects malformed stored flow state and malformed new flows', () => {
    const storage = memoryStorage();
    storage.setItem(CONSULTATION_FLOW_STORAGE_KEY, '{"consultationId":"","accessToken":"token"}');
    expect(loadConsultationFlow(storage)).toBeNull();

    storage.setItem(CONSULTATION_FLOW_STORAGE_KEY, 'not-json');
    expect(loadConsultationFlow(storage)).toBeNull();

    expect(() =>
      saveConsultationFlow({ consultationId: '', accessToken: 'token' }, storage),
    ).toThrow();
  });

  it('treats storage failures as unavailable rather than throwing', () => {
    const blocked: ConsultationFlowStorage = {
      getItem: () => {
        throw new Error('blocked');
      },
      setItem: () => {
        throw new Error('blocked');
      },
      removeItem: () => {
        throw new Error('blocked');
      },
    };
    expect(() =>
      saveConsultationFlow({ consultationId: 'consult-1', accessToken: 'token' }, blocked),
    ).not.toThrow();
    expect(loadConsultationFlow(blocked)).toBeNull();
    expect(() => clearConsultationFlow(blocked)).not.toThrow();
  });
});
