type EventHandler = (data: Record<string, unknown>) => void;

const KNOWN_EVENT_TYPES = [
  'run_started', 'run_finished', 'plan_generated', 'task_created',
  'task_started', 'task_completed', 'agent_started', 'agent_finished',
  'agent_thought', 'tool_started', 'tool_completed', 'evidence_added',
  'reflection_started', 'reflection_completed', 'report_generated',
  'trace', 'checkpoint', 'error', 'finalize', 'user_input_request',
];

export class SSEManager {
  private source: EventSource | null = null;
  private url: string;
  private handlers = new Map<string, Set<EventHandler>>();
  private allHandlers = new Set<EventHandler>();
  private lastEventId: string | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private reconnectDelay = 1000;
  private maxReconnectDelay = 30000;
  private _status: 'connecting' | 'open' | 'closed' | 'reconnecting' = 'closed';
  private statusListeners = new Set<(s: string) => void>();
  private manualClose = false;

  constructor(url: string) {
    this.url = url;
  }

  get status() {
    return this._status;
  }

  onStatusChange(fn: (s: string) => void) {
    this.statusListeners.add(fn);
    return () => this.statusListeners.delete(fn);
  }

  private setStatus(s: typeof this._status) {
    this._status = s;
    this.statusListeners.forEach((fn) => fn(s));
  }

  on(eventType: string, handler: EventHandler): () => void {
    if (!this.handlers.has(eventType)) this.handlers.set(eventType, new Set());
    this.handlers.get(eventType)!.add(handler);
    return () => this.handlers.get(eventType)?.delete(handler);
  }

  onAny(handler: EventHandler): () => void {
    this.allHandlers.add(handler);
    return () => this.allHandlers.delete(handler);
  }

  connect() {
    if (this.source) return;
    this.manualClose = false;
    this._connect();
  }

  private _connect() {
    this.setStatus(this.lastEventId ? 'reconnecting' : 'connecting');

    const es = new EventSource(this.url);
    this.source = es;

    es.onopen = () => {
      this.setStatus('open');
      this.reconnectDelay = 1000;
    };

    es.onerror = () => {
      es.close();
      this.source = null;
      if (!this.manualClose) {
        this._scheduleReconnect();
      }
    };

    es.addEventListener('heartbeat', () => {});

    es.onmessage = (e: MessageEvent) => {
      if (e.lastEventId) this.lastEventId = e.lastEventId;
      this._dispatch('message', e.data);
    };

    for (const type of KNOWN_EVENT_TYPES) {
      es.addEventListener(type, ((e: MessageEvent) => {
        if (e.lastEventId) this.lastEventId = e.lastEventId;
        this._dispatch(type, e.data);
      }) as EventListener);
    }
  }

  private _dispatch(eventType: string, rawData: string) {
    let data: Record<string, unknown>;
    try {
      data = JSON.parse(rawData);
    } catch {
      data = { raw: rawData };
    }
    this.handlers.get(eventType)?.forEach((fn) => fn(data));
    this.allHandlers.forEach((fn) => fn({ ...data, _eventType: eventType }));
  }

  private _scheduleReconnect() {
    this.setStatus('reconnecting');
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this._connect();
    }, this.reconnectDelay);
    this.reconnectDelay = Math.min(this.reconnectDelay * 2, this.maxReconnectDelay);
  }

  close() {
    this.manualClose = true;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.source?.close();
    this.source = null;
    this.setStatus('closed');
  }
}
