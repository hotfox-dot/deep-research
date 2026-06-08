import { useState, useEffect, useRef } from 'react';
import type { UserInputRequest } from '../types';
import { SSEManager } from '../services/sse';

export function useUserInputSSE(runId: string | null) {
  const [pendingQuestion, setPendingQuestion] = useState<UserInputRequest | null>(null);
  const managerRef = useRef<SSEManager | null>(null);

  useEffect(() => {
    if (!runId) return;

    const manager = new SSEManager(`/api/stream/user-input?run_id=${encodeURIComponent(runId)}`);
    managerRef.current = manager;

    const unsub = manager.on('user_input_request', (data) => {
      setPendingQuestion(data as unknown as UserInputRequest);
    });

    manager.connect();

    return () => {
      unsub();
      manager.close();
      managerRef.current = null;
      setPendingQuestion(null);
    };
  }, [runId]);

  const clearQuestion = () => setPendingQuestion(null);

  return { pendingQuestion, clearQuestion };
}
