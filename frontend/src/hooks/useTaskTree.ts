import { useState, useEffect, useRef, useCallback } from 'react';
import type { TaskNode, EventRecord } from '../types';
import { api } from '../services/api';

const TREE_EVENTS = new Set([
  'task_created', 'task_started', 'task_completed',
  'run_started', 'run_finished',
]);
const DEBOUNCE_MS = 200;

export function useTaskTree(runId: string, events: EventRecord[]) {
  const [tree, setTree] = useState<TaskNode | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout>>();
  const prevLenRef = useRef(0);

  const fetchTree = useCallback(async () => {
    try {
      const t = await api.getTaskTree(runId);
      setTree(t);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load task tree');
    } finally {
      setLoading(false);
    }
  }, [runId]);

  // Initial fetch
  useEffect(() => {
    fetchTree();
  }, [fetchTree]);

  // Refetch when relevant events arrive
  useEffect(() => {
    if (events.length <= prevLenRef.current) return;
    const newEvents = events.slice(prevLenRef.current);
    prevLenRef.current = events.length;

    const hasTreeEvent = newEvents.some((e) => TREE_EVENTS.has(e.event_type));
    if (!hasTreeEvent) return;

    clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(fetchTree, DEBOUNCE_MS);

    return () => clearTimeout(debounceRef.current);
  }, [events, fetchTree]);

  return { tree, loading, error, refresh: fetchTree };
}
