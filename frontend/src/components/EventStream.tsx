import { useRef, useEffect, useState } from 'react';
import type { EventRecord } from '../types';

interface Props {
  events: EventRecord[];
  selectedEventId?: string;
  onSelectEvent: (eventId: string) => void;
}

const TYPE_COLORS: Record<string, string> = {
  run_started: 'text-purple-600',
  run_finished: 'text-purple-600',
  plan_generated: 'text-purple-500',
  task_created: 'text-blue-600',
  task_started: 'text-blue-500',
  task_completed: 'text-blue-400',
  agent_started: 'text-teal-600',
  agent_finished: 'text-teal-500',
  agent_thought: 'text-teal-400',
  tool_started: 'text-orange-500',
  tool_completed: 'text-orange-400',
  evidence_added: 'text-green-600',
  report_generated: 'text-green-500',
  error: 'text-red-600',
};

function formatTime(ts: string): string {
  try {
    return new Date(ts).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  } catch {
    return ts.slice(11, 19);
  }
}

function eventSummary(e: EventRecord): string {
  const p = e.payload;
  switch (e.event_type) {
    case 'run_started': return `Q: ${String(p.question ?? '').slice(0, 60)}`;
    case 'task_created': return `${p.total ?? '?'} tasks`;
    case 'agent_thought': return String(p.thought ?? '').slice(0, 80);
    case 'tool_started': return String(p.tool ?? '');
    case 'tool_completed': return `${p.tool ?? ''} → ${p.status ?? ''}`;
    case 'evidence_added': return String(p.observation ?? '').slice(0, 60);
    case 'report_generated': return `(${String(p.final_answer ?? '').length} chars)`;
    case 'error': return String(p.error ?? '').slice(0, 60);
    default: return '';
  }
}

export default function EventStream({ events, selectedEventId, onSelectEvent }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [autoScroll, setAutoScroll] = useState(true);
  const [filter, setFilter] = useState('');

  useEffect(() => {
    if (autoScroll && containerRef.current) {
      containerRef.current.scrollTop = containerRef.current.scrollHeight;
    }
  }, [events, autoScroll]);

  const handleScroll = () => {
    const el = containerRef.current;
    if (!el) return;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 100;
    setAutoScroll(atBottom);
  };

  const filtered = filter
    ? events.filter((e) => e.event_type.includes(filter))
    : events;

  return (
    <div className="flex flex-col h-full">
      <div className="shrink-0 px-3 py-2 border-b border-gray-200 flex items-center gap-2">
        <h3 className="text-sm font-semibold text-gray-700">Events</h3>
        <input
          className="flex-1 text-xs rounded border border-gray-200 px-2 py-1 focus:outline-none focus:ring-1 focus:ring-blue-500"
          placeholder="Filter by type..."
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
        <span className="text-xs text-gray-400">{filtered.length}</span>
      </div>

      <div
        ref={containerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto relative"
      >
        <ul className="divide-y divide-gray-50">
          {filtered.map((e) => (
            <li key={e.event_id}>
              <button
                type="button"
                className={`w-full text-left px-3 py-1.5 text-xs hover:bg-gray-50 transition-colors ${
                  e.event_id === selectedEventId ? 'bg-blue-50' : ''
                }`}
                onClick={() => onSelectEvent(e.event_id)}
              >
                <span className="text-gray-400 font-mono mr-2">{formatTime(e.timestamp)}</span>
                <span className={`font-medium mr-2 ${TYPE_COLORS[e.event_type] ?? 'text-gray-600'}`}>
                  {e.event_type}
                </span>
                {e.task_id && (
                  <span className="text-gray-400 mr-2 max-w-[120px] truncate inline-block align-bottom" title={e.task_id}>
                    [{e.task_id}]
                  </span>
                )}
                <span className="text-gray-500">{eventSummary(e)}</span>
              </button>
            </li>
          ))}
        </ul>

        {!autoScroll && (
          <button
            type="button"
            className="sticky bottom-2 left-1/2 -translate-x-1/2 bg-blue-600 text-white text-xs px-3 py-1 rounded-full shadow-lg hover:bg-blue-700 transition-colors"
            onClick={() => {
              setAutoScroll(true);
              containerRef.current?.scrollTo({ top: containerRef.current.scrollHeight, behavior: 'smooth' });
            }}
          >
            ↓ New events
          </button>
        )}
      </div>
    </div>
  );
}
