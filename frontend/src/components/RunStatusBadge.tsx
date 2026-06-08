interface Props {
  status: string | null;
}

const STATUS_MAP: Record<string, { label: string; color: string; pulse: boolean }> = {
  running: { label: 'Running', color: 'bg-blue-500', pulse: true },
  starting: { label: 'Starting', color: 'bg-blue-400', pulse: true },
  waiting_input: { label: 'Waiting', color: 'bg-amber-500', pulse: true },
  completed: { label: 'Done', color: 'bg-green-500', pulse: false },
  failed: { label: 'Failed', color: 'bg-red-500', pulse: false },
};

export default function RunStatusBadge({ status }: Props) {
  const s = STATUS_MAP[status ?? ''] ?? { label: status ?? 'Unknown', color: 'bg-gray-400', pulse: false };

  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium">
      <span className={`relative flex h-2 w-2`}>
        {s.pulse && (
          <span className={`absolute inline-flex h-full w-full animate-ping rounded-full opacity-75 ${s.color}`} />
        )}
        <span className={`relative inline-flex h-2 w-2 rounded-full ${s.color}`} />
      </span>
      {s.label}
    </span>
  );
}
