import type {
  RunInfo,
  RunCreateRequest,
  RunCreateResponse,
  RunStatusResponse,
  TaskNode,
  TaskDetail,
  EventRecord,
  InitialState,
} from '../types';

const BASE = '/api';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body}`);
  }
  return res.json();
}

export const api = {
  listRuns: (params?: { limit?: number; offset?: number; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.limit) qs.set('limit', String(params.limit));
    if (params?.offset) qs.set('offset', String(params.offset));
    if (params?.status) qs.set('status', params.status);
    const query = qs.toString();
    return request<RunInfo[]>(`/runs${query ? '?' + query : ''}`);
  },

  getRun: (runId: string) =>
    request<RunInfo>(`/runs/${runId}`),

  createRun: (body: RunCreateRequest) =>
    request<RunCreateResponse>('/runs', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  getRunStatus: (runId: string) =>
    request<RunStatusResponse>(`/runs/${runId}/status`),

  submitResponse: (runId: string, response: string) =>
    request<{ status: string; run_id: string }>(`/runs/${runId}/respond`, {
      method: 'POST',
      body: JSON.stringify({ response }),
    }),

  cancelRun: (runId: string) =>
    request<{ status: string; run_id: string }>(`/runs/${runId}/cancel`, {
      method: 'POST',
    }),

  deleteRun: (runId: string) =>
    request<{ status: string; run_id: string }>(`/runs/${runId}`, {
      method: 'DELETE',
    }),

  getTaskTree: (runId: string) =>
    request<TaskNode>(`/runs/${runId}/tasks`),

  getTaskDetail: (taskId: string, runId: string) =>
    request<TaskDetail>(`/tasks/${taskId}?run_id=${encodeURIComponent(runId)}`),

  listEvents: (params: {
    run_id?: string;
    task_id?: string;
    event_type?: string;
    since?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.run_id) qs.set('run_id', params.run_id);
    if (params.task_id) qs.set('task_id', params.task_id);
    if (params.event_type) qs.set('event_type', params.event_type);
    if (params.since) qs.set('since', params.since);
    if (params.limit) qs.set('limit', String(params.limit));
    return request<EventRecord[]>(`/events?${qs.toString()}`);
  },

  getEvent: (eventId: string) =>
    request<EventRecord>(`/events/${eventId}`),

  getState: (runId?: string) => {
    const qs = new URLSearchParams();
    if (runId) qs.set('run_id', runId);
    const query = qs.toString();
    return request<InitialState>(`/state${query ? '?' + query : ''}`);
  },
};
