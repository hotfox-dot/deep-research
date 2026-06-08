import { useParams, useNavigate } from 'react-router-dom';
import { useState, useEffect } from 'react';
import { useRuns } from '../hooks/useRuns';
import { useRunDetail } from '../hooks/useRunDetail';
import { useEventStream } from '../hooks/useEventStream';
import { useUserInputSSE } from '../hooks/useUserInputSSE';
import { useTaskTree } from '../hooks/useTaskTree';
import { api } from '../services/api';
import StatusBar from '../components/StatusBar';
import RunList from '../components/RunList';
import TaskTree from '../components/TaskTree';
import EventStream from '../components/EventStream';
import EventDetail from '../components/EventDetail';
import ClarifyDialog from '../components/ClarifyDialog';
import ReportViewer from '../components/ReportViewer';

type Panel = 'runs' | 'tree' | 'events';

export default function RunDetailPage() {
  const { runId } = useParams<{ runId: string }>();
  const navigate = useNavigate();
  const { runs, refresh: refreshRuns } = useRuns();
  const { status } = useRunDetail(runId!);
  const { events, sseStatus } = useEventStream(runId!);
  const { pendingQuestion, clearQuestion } = useUserInputSSE(runId!);
  const { tree, loading: treeLoading } = useTaskTree(runId!, events);

  const [selectedEventId, setSelectedEventId] = useState<string>();
  const [selectedTaskId, setSelectedTaskId] = useState<string>();
  const [showReport, setShowReport] = useState(false);
  const [activePanel, setActivePanel] = useState<Panel>('tree');

  const reportEvent = events.find((e) => e.event_type === 'report_generated');
  const selectedEvent = events.find((e) => e.event_id === selectedEventId) ?? null;

  // Keyboard shortcuts
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (showReport) setShowReport(false);
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [showReport]);

  const handleClarifySubmit = async (response: string) => {
    await api.submitResponse(runId!, response);
    clearQuestion();
  };

  const handleCancel = async (id: string) => {
    try {
      await api.cancelRun(id);
      await refreshRuns();
    } catch (e) {
      alert(e instanceof Error ? e.message : 'Failed to cancel run');
    }
  };

  const handleDelete = async (id: string) => {
    if (!confirm('Delete this run?')) return;
    try {
      await api.deleteRun(id);
      await refreshRuns();
      if (id === runId) navigate('/');
    } catch (e) {
      alert(e instanceof Error ? e.message : 'Failed to delete run');
    }
  };

  return (
    <div className="h-full flex flex-col">
      {/* Top bar */}
      <div className="shrink-0 bg-white border-b border-gray-200 px-4 md:px-6 py-2 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <button
            type="button"
            className="text-sm text-blue-600 hover:underline"
            onClick={() => navigate('/')}
          >
            &larr; Back
          </button>
          <StatusBar sseStatus={sseStatus} runId={runId} />
        </div>
        <div className="flex items-center gap-2">
          {status?.status === 'waiting_input' && (
            <span className="text-xs text-amber-600 font-medium animate-pulse">Waiting for input...</span>
          )}
          {reportEvent && !showReport && (
            <button
              type="button"
              className="text-xs bg-green-100 text-green-700 px-3 py-1 rounded-full hover:bg-green-200 transition-colors"
              onClick={() => setShowReport(true)}
            >
              View Report
            </button>
          )}
        </div>
      </div>

      {/* Mobile tab switcher */}
      <div className="shrink-0 md:hidden flex border-b border-gray-200 bg-white">
        {(['runs', 'tree', 'events'] as Panel[]).map((p) => (
          <button
            key={p}
            type="button"
            className={`flex-1 py-2 text-sm font-medium capitalize transition-colors ${
              activePanel === p
                ? 'text-blue-600 border-b-2 border-blue-600'
                : 'text-gray-500 hover:text-gray-700'
            }`}
            onClick={() => setActivePanel(p)}
          >
            {p === 'runs' ? 'Runs' : p === 'tree' ? 'Task Tree' : 'Events'}
          </button>
        ))}
      </div>

      {pendingQuestion && (
        <ClarifyDialog
          question={pendingQuestion.question}
          onSubmit={handleClarifySubmit}
        />
      )}

      {reportEvent && showReport && (
        <ReportViewer
          answer={String(reportEvent.payload.final_answer ?? '')}
          onClose={() => setShowReport(false)}
        />
      )}

      {/* Three-panel layout */}
      <div className="flex-1 overflow-hidden md:grid md:grid-cols-[240px_1fr_1fr]">
        {/* Left: Run list */}
        <aside className={`overflow-y-auto border-r border-gray-200 bg-white ${
          activePanel === 'runs' ? 'block' : 'hidden md:block'
        }`}>
          <RunList
            runs={runs}
            selectedRunId={runId}
            onSelect={(id) => navigate(`/runs/${id}`)}
            onCancel={handleCancel}
            onDelete={handleDelete}
          />
        </aside>

        {/* Center: Task tree */}
        <section className={`overflow-y-auto border-r border-gray-200 p-4 ${
          activePanel === 'tree' ? 'block' : 'hidden md:block'
        }`}>
          <TaskTree
            root={tree}
            loading={treeLoading}
            selectedTaskId={selectedTaskId}
            onSelectTask={setSelectedTaskId}
          />
        </section>

        {/* Right: Event stream + detail */}
        <section className={`flex flex-col overflow-hidden ${
          activePanel === 'events' ? 'flex' : 'hidden md:flex'
        }`}>
          <div className="flex-1 overflow-hidden">
            <EventStream
              events={events}
              selectedEventId={selectedEventId}
              onSelectEvent={setSelectedEventId}
            />
          </div>
          <div className="shrink-0 max-h-[40%] overflow-y-auto border-t border-gray-200">
            <EventDetail event={selectedEvent} />
          </div>
        </section>
      </div>
    </div>
  );
}
