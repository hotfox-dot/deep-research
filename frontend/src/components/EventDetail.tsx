import type { EventRecord } from '../types';

interface Props {
  event: EventRecord | null;
}

function JsonView({ data }: { data: unknown }) {
  const json = JSON.stringify(data, null, 2);
  return (
    <pre className="text-xs bg-gray-50 rounded p-3 overflow-auto max-h-64 whitespace-pre-wrap break-words font-mono text-gray-700">
      {json}
    </pre>
  );
}

export default function EventDetail({ event }: Props) {
  if (!event) {
    return (
      <div className="p-4 text-sm text-gray-400">
        Select an event to view details.
      </div>
    );
  }

  return (
    <div className="p-4 space-y-3 border-t border-gray-200">
      <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
        <span className="text-gray-500">Event ID</span>
        <span className="font-mono text-gray-700 break-all">{event.event_id}</span>
        <span className="text-gray-500">Type</span>
        <span className="font-medium text-gray-800">{event.event_type}</span>
        <span className="text-gray-500">Timestamp</span>
        <span className="text-gray-700">{event.timestamp}</span>
        {event.task_id && (
          <>
            <span className="text-gray-500">Task</span>
            <span className="text-gray-700">{event.task_id}</span>
          </>
        )}
        {event.agent_id && (
          <>
            <span className="text-gray-500">Agent</span>
            <span className="text-gray-700">{event.agent_id}</span>
          </>
        )}
      </div>

      {/* Special rendering for key event types */}
      {event.event_type === 'report_generated' && event.payload.final_answer && (
        <div>
          <h4 className="text-xs font-semibold text-gray-600 mb-1">Final Report</h4>
          <pre className="text-xs bg-green-50 rounded p-3 overflow-auto max-h-96 whitespace-pre-wrap break-words text-gray-800">
            {String(event.payload.final_answer)}
          </pre>
        </div>
      )}

      {event.event_type === 'agent_thought' && (
        <div className="space-y-2">
          {event.payload.thought && (
            <div>
              <h4 className="text-xs font-semibold text-gray-600 mb-1">Thought</h4>
              <p className="text-xs bg-teal-50 rounded p-2 text-gray-800">{String(event.payload.thought)}</p>
            </div>
          )}
          {event.payload.action && (
            <div>
              <h4 className="text-xs font-semibold text-gray-600 mb-1">Action</h4>
              <p className="text-xs bg-orange-50 rounded p-2 text-gray-800">{String(event.payload.action)}</p>
            </div>
          )}
        </div>
      )}

      {event.event_type === 'evidence_added' && event.payload.observation && (
        <div>
          <h4 className="text-xs font-semibold text-gray-600 mb-1">Observation</h4>
          <p className="text-xs bg-green-50 rounded p-2 text-gray-800">{String(event.payload.observation)}</p>
        </div>
      )}

      <div>
        <h4 className="text-xs font-semibold text-gray-600 mb-1">Payload</h4>
        <JsonView data={event.payload} />
      </div>
    </div>
  );
}
