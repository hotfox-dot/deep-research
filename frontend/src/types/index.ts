export interface RunInfo {
  run_id: string;
  task_name: string | null;
  task_num: number | null;
  created_at: string | null;
  trace_dir: string;
  events_path: string;
  status: string | null;
}

export interface RunCreateRequest {
  question: string;
  model?: string;
  serpapi_key?: string;
  tavily_api_key?: string;
  num_results?: number;
  max_iterations?: number;
  skip_clarification?: boolean;
  verbose?: boolean;
  trace_enabled?: boolean;
  tool_names?: string;
}

export interface RunCreateResponse {
  run_id: string;
  status: string;
}

export interface RunStatusResponse {
  run_id: string;
  status: string;
  error: string | null;
}

export interface TaskNode {
  task_id: string;
  title: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  meta: Record<string, unknown>;
  children: TaskNode[];
}

export interface TaskDetail {
  task: TaskNode;
  events: EventRecord[];
}

export interface EventRecord {
  event_id: string;
  timestamp: string;
  event_type: string;
  run_id: string;
  task_id: string | null;
  agent_id: string | null;
  payload: Record<string, unknown>;
}

export interface UserInputRequest {
  run_id: string;
  question: string;
}

export interface InitialState {
  runs: RunInfo[];
  events: EventRecord[];
}
