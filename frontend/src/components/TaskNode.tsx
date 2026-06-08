import { useState } from 'react';
import type { TaskNode as TaskNodeType } from '../types';

interface Props {
  node: TaskNodeType;
  depth: number;
  selectedTaskId?: string;
  onSelectTask: (taskId: string) => void;
}

const STATUS_COLOR: Record<string, string> = {
  unknown: 'bg-gray-300',
  created: 'bg-gray-400',
  running: 'bg-blue-500',
  completed: 'bg-green-500',
  failed: 'bg-red-500',
};

function formatDuration(start: string | null, end: string | null): string | null {
  if (!start) return null;
  const s = new Date(start).getTime();
  const e = end ? new Date(end).getTime() : Date.now();
  const sec = Math.round((e - s) / 1000);
  if (sec < 60) return `${sec}s`;
  const min = Math.floor(sec / 60);
  return `${min}m${sec % 60}s`;
}

export default function TaskNodeComponent({ node, depth, selectedTaskId, onSelectTask }: Props) {
  const [expanded, setExpanded] = useState(true);
  const hasChildren = node.children.length > 0;
  const duration = formatDuration(node.started_at, node.completed_at);
  const isSelected = node.task_id === selectedTaskId;

  return (
    <div>
      <div
        className={`flex items-center gap-2 py-1 px-2 rounded cursor-pointer text-sm hover:bg-gray-100 ${
          isSelected ? 'bg-blue-50' : ''
        }`}
        style={{ paddingLeft: `${depth * 16 + 8}px` }}
        onClick={() => onSelectTask(node.task_id)}
      >
        {hasChildren ? (
          <button
            type="button"
            className="w-4 h-4 flex items-center justify-center text-gray-400 hover:text-gray-600"
            onClick={(e) => {
              e.stopPropagation();
              setExpanded(!expanded);
            }}
          >
            {expanded ? '▼' : '▶'}
          </button>
        ) : (
          <span className="w-4" />
        )}

        <span className={`h-2.5 w-2.5 rounded-full shrink-0 ${STATUS_COLOR[node.status] ?? STATUS_COLOR.unknown}`} />

        <span className="truncate flex-1 text-gray-800">{node.title}</span>

        {duration && (
          <span className="text-xs text-gray-400 shrink-0">{duration}</span>
        )}
      </div>

      {expanded && hasChildren && (
        <div>
          {node.children.map((child) => (
            <TaskNodeComponent
              key={child.task_id}
              node={child}
              depth={depth + 1}
              selectedTaskId={selectedTaskId}
              onSelectTask={onSelectTask}
            />
          ))}
        </div>
      )}
    </div>
  );
}
