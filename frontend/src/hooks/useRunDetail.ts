import { useState, useEffect, useRef } from 'react';
import type { RunInfo, RunStatusResponse } from '../types';
import { api } from '../services/api';

const POLL_INTERVAL = 3000;
const TERMINAL = new Set(['completed', 'failed']);

export function useRunDetail(runId: string) {
  const [run, setRun] = useState<RunInfo | null>(null);
  const [status, setStatus] = useState<RunStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const timerRef = useRef<ReturnType<typeof setInterval>>();

  useEffect(() => {
    let cancelled = false;

    api.getRun(runId).then((r) => {
      if (!cancelled) setRun(r);
    }).catch((e) => {
      if (!cancelled) setError(e instanceof Error ? e.message : 'Failed to load run');
    }).finally(() => {
      if (!cancelled) setLoading(false);
    });

    const poll = async () => {
      try {
        const s = await api.getRunStatus(runId);
        if (cancelled) return;
        setStatus(s);
        if (TERMINAL.has(s.status)) {
          clearInterval(timerRef.current);
        }
      } catch {
        // ignore poll errors
      }
    };

    poll();
    timerRef.current = setInterval(poll, POLL_INTERVAL);

    return () => {
      cancelled = true;
      clearInterval(timerRef.current);
    };
  }, [runId]);

  return { run, status, loading, error };
}
