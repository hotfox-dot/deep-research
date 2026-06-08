interface Props {
  sseStatus: string;
  runId?: string;
}

const STATUS_CONFIG: Record<string, { label: string; color: string }> = {
  open: { label: 'Connected', color: 'bg-green-500' },
  connecting: { label: 'Connecting...', color: 'bg-yellow-500' },
  reconnecting: { label: 'Reconnecting...', color: 'bg-amber-500' },
  closed: { label: 'Disconnected', color: 'bg-red-500' },
};

export default function StatusBar({ sseStatus, runId }: Props) {
  const cfg = STATUS_CONFIG[sseStatus] ?? STATUS_CONFIG.closed;

  return (
    <div className="flex items-center gap-3 text-sm text-gray-600">
      <span className="inline-flex items-center gap-1.5">
        <span className={`h-2 w-2 rounded-full ${cfg.color}`} />
        {cfg.label}
      </span>
      {runId && (
        <span className="font-mono text-xs text-gray-400">
          {runId}
        </span>
      )}
    </div>
  );
}
