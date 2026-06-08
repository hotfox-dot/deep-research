import type { RunInfo } from '../types';
import RunStatusBadge from './RunStatusBadge';

interface Props {
  runs: RunInfo[];
  selectedRunId?: string;
  onSelect: (runId: string) => void;
  onCancel?: (runId: string) => void;
  onDelete?: (runId: string) => void;
}

export default function RunList({ runs, selectedRunId, onSelect, onCancel, onDelete }: Props) {
  if (runs.length === 0) {
    return <p className="text-sm text-gray-400 p-4">No runs yet.</p>;
  }

  return (
    <ul className="divide-y divide-gray-100">
      {runs.map((run) => {
        const isActive = run.status === 'running' || run.status === 'starting' || run.status === 'waiting_input';

        return (
          <li key={run.run_id} className="group relative">
            <button
              type="button"
              className={`w-full text-left px-4 py-3 hover:bg-gray-50 transition-colors ${
                run.run_id === selectedRunId ? 'bg-blue-50 border-l-2 border-blue-500' : ''
              }`}
              onClick={() => onSelect(run.run_id)}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-mono text-gray-700 truncate">
                  {run.run_id.slice(0, 16)}
                </span>
                <RunStatusBadge status={run.status} />
              </div>
              {run.created_at && (
                <time className="text-xs text-gray-400 mt-1 block">
                  {new Date(run.created_at).toLocaleString()}
                </time>
              )}
            </button>

            {/* Action buttons */}
            <div className="absolute top-2 right-2 flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
              {isActive && onCancel && (
                <button
                  type="button"
                  title="Cancel run"
                  className="w-6 h-6 flex items-center justify-center rounded bg-amber-100 text-amber-700 hover:bg-amber-200 text-xs"
                  onClick={(e) => {
                    e.stopPropagation();
                    onCancel(run.run_id);
                  }}
                >
                  ■
                </button>
              )}
              {onDelete && (
                <button
                  type="button"
                  title="Delete run"
                  className="w-6 h-6 flex items-center justify-center rounded bg-red-100 text-red-600 hover:bg-red-200 text-xs"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDelete(run.run_id);
                  }}
                >
                  ✕
                </button>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
