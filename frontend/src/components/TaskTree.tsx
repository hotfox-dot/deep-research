import type { TaskNode } from '../types';
import TaskNodeComponent from './TaskNode';

interface Props {
  root: TaskNode | null;
  loading?: boolean;
  selectedTaskId?: string;
  onSelectTask: (taskId: string) => void;
}

export default function TaskTree({ root, loading, selectedTaskId, onSelectTask }: Props) {
  if (loading) {
    return (
      <div className="space-y-2 p-4">
        {[1, 2, 3].map((i) => (
          <div key={i} className="h-8 bg-gray-100 rounded animate-pulse" />
        ))}
      </div>
    );
  }

  if (!root) {
    return <p className="text-sm text-gray-400 p-4">No task data yet.</p>;
  }

  const children = root.children.length > 0 ? root.children : [root];

  return (
    <div className="space-y-0.5">
      <h3 className="text-sm font-semibold text-gray-700 mb-2 px-2">Task Tree</h3>
      {children.map((node) => (
        <TaskNodeComponent
          key={node.task_id}
          node={node}
          depth={0}
          selectedTaskId={selectedTaskId}
          onSelectTask={onSelectTask}
        />
      ))}
    </div>
  );
}
