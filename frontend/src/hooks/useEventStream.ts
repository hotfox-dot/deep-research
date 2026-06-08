import { useState, useEffect, useRef, useCallback } from 'react';
import type { EventRecord } from '../types';
import { SSEManager } from '../services/sse';
import { api } from '../services/api';

const FLUSH_INTERVAL = 300;
const IMMEDIATE_TYPES = new Set(['run_finished', 'report_generated', 'error', 'user_input_request']);

export function useEventStream(runId: string | null) {
  const [events, setEvents] = useState<EventRecord[]>([]);
  const [sseStatus, setSseStatus] = useState('closed');
  const bufferRef = useRef<EventRecord[]>([]);
  const seenIdsRef = useRef(new Set<string>());
  const managerRef = useRef<SSEManager | null>(null);

  const flush = useCallback(() => {
    if (bufferRef.current.length === 0) return;
    const batch = bufferRef.current.splice(0);
    setEvents((prev) => [...prev, ...batch]);
  }, []);

  useEffect(() => {
    if (!runId) return;

    // Load initial events
    api.getState(runId).then((state) => {
      for (const ev of state.events) {
        if (!seenIdsRef.current.has(ev.event_id)) {
          seenIdsRef.current.add(ev.event_id);
          bufferRef.current.push(ev);
        }
      }
      flush();
    }).catch(() => {});

    const manager = new SSEManager(`/api/stream?run_id=${encodeURIComponent(runId)}`);
    managerRef.current = manager;

    const unsubStatus = manager.onStatusChange((s) => {
      setSseStatus(s);
      // On reconnect, backfill missed events
      if (s === 'open' && managerRef.current === manager) {
        api.getState(runId).then((state) => {
          let hasNew = false;
          for (const ev of state.events) {
            if (!seenIdsRef.current.has(ev.event_id)) {
              seenIdsRef.current.add(ev.event_id);
              bufferRef.current.push(ev);
              hasNew = true;
            }
          }
          if (hasNew) flush();
        }).catch(() => {});
      }
    });

    const unsubEvent = manager.onAny((data) => {
      const event = data as unknown as EventRecord;
      if (event.event_id && !seenIdsRef.current.has(event.event_id)) {
        seenIdsRef.current.add(event.event_id);
        bufferRef.current.push(event);
        if (IMMEDIATE_TYPES.has(event.event_type)) {
          flush();
        }
      }
    });

    manager.connect();

    const interval = setInterval(flush, FLUSH_INTERVAL);

    return () => {
      clearInterval(interval);
      unsubStatus();
      unsubEvent();
      manager.close();
      managerRef.current = null;
      // Flush remaining buffer
      flush();
      setEvents([]);
      bufferRef.current = [];
      seenIdsRef.current.clear();
    };
  }, [runId, flush]);

  return { events, sseStatus, connected: sseStatus === 'open' };
}
