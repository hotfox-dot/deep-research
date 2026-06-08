import { useNavigate } from 'react-router-dom';
import CreateRunForm from '../components/CreateRunForm';
import RunList from '../components/RunList';
import { useRuns } from '../hooks/useRuns';
import { api } from '../services/api';
import { useState } from 'react';
import type { RunCreateRequest } from '../types';

export default function RunsPage() {
  const navigate = useNavigate();
  const { runs, loading, error, refresh } = useRuns();
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState('');

  const handleCreate = async (req: RunCreateRequest) => {
    setCreating(true);
    setCreateError('');
    try {
      const res = await api.createRun(req);
      await refresh();
      navigate(`/runs/${res.run_id}`);
    } catch (e) {
      setCreateError(e instanceof Error ? e.message : 'Failed to create run');
    } finally {
      setCreating(false);
    }
  };

  const handleCancel = async (runId: string) => {
    try {
      await api.cancelRun(runId);
      await refresh();
    } catch (e) {
      alert(e instanceof Error ? e.message : 'Failed to cancel run');
    }
  };

  const handleDelete = async (runId: string) => {
    if (!confirm('Delete this run?')) return;
    try {
      await api.deleteRun(runId);
      await refresh();
    } catch (e) {
      alert(e instanceof Error ? e.message : 'Failed to delete run');
    }
  };

  return (
    <div className="h-full flex flex-col md:flex-row">
      <aside className="md:w-[400px] shrink-0 border-b md:border-b-0 md:border-r border-gray-200 bg-white p-6 overflow-y-auto">
        <h2 className="text-lg font-semibold mb-4">New Research</h2>
        {createError && (
          <div className="mb-4 rounded-md bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
            {createError}
          </div>
        )}
        <CreateRunForm onSubmit={handleCreate} loading={creating} />
      </aside>
      <section className="flex-1 overflow-y-auto">
        <div className="p-6">
          <h2 className="text-lg font-semibold mb-4">Recent Runs</h2>
          {error && (
            <div className="mb-4 rounded-md bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
              {error}
            </div>
          )}
          {loading ? (
            <div className="space-y-3">
              {[1, 2, 3].map((i) => (
                <div key={i} className="h-14 bg-gray-100 rounded animate-pulse" />
              ))}
            </div>
          ) : (
            <RunList
              runs={runs}
              onSelect={(id) => navigate(`/runs/${id}`)}
              onCancel={handleCancel}
              onDelete={handleDelete}
            />
          )}
        </div>
      </section>
    </div>
  );
}
