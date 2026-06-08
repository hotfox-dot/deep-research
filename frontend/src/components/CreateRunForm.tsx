import { useState } from 'react';
import type { RunCreateRequest } from '../types';

interface Props {
  onSubmit: (req: RunCreateRequest) => Promise<void>;
  loading: boolean;
}

const AVAILABLE_TOOLS = [
  { id: 'tavily_search', label: 'Tavily Search' },
  { id: 'summarise_note', label: 'Summarise Note' },
  { id: 'write_word', label: 'Write Word' },
  { id: 'think_tool', label: 'Think Tool' },
  { id: 'cli_ask_user', label: 'CLI Ask User' },
];

const DEFAULT_TOOLS = new Set(['tavily_search', 'summarise_note', 'write_word', 'think_tool']);

export default function CreateRunForm({ onSubmit, loading }: Props) {
  const [question, setQuestion] = useState('');
  const [tavilyKey, setTavilyKey] = useState('');
  const [serpapiKey, setSerpapiKey] = useState('');
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [model, setModel] = useState('qwen3:32b');
  const [numResults, setNumResults] = useState(5);
  const [maxIterations, setMaxIterations] = useState(3);
  const [skipClarification, setSkipClarification] = useState(false);
  const [enabledTools, setEnabledTools] = useState<Set<string>>(DEFAULT_TOOLS);
  const [error, setError] = useState('');

  const toggleTool = (id: string) => {
    setEnabledTools((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    if (!question.trim()) {
      setError('Please enter a research question.');
      return;
    }
    if (!tavilyKey.trim() && !serpapiKey.trim()) {
      setError('At least one API key is required (Tavily or SerpAPI).');
      return;
    }
    if (enabledTools.size === 0) {
      setError('Please select at least one tool.');
      return;
    }

    await onSubmit({
      question: question.trim(),
      model,
      tavily_api_key: tavilyKey.trim() || undefined,
      serpapi_key: serpapiKey.trim() || undefined,
      num_results: numResults,
      max_iterations: maxIterations,
      skip_clarification: skipClarification,
      tool_names: Array.from(enabledTools).join(','),
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">Research Question</label>
        <textarea
          className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent resize-none"
          rows={4}
          placeholder="Enter your research question..."
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
      </div>

      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">Tavily API Key</label>
        <input
          type="password"
          className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
          placeholder="tvly-..."
          value={tavilyKey}
          onChange={(e) => setTavilyKey(e.target.value)}
        />
      </div>

      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">SerpAPI Key</label>
        <input
          type="password"
          className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
          placeholder="Optional"
          value={serpapiKey}
          onChange={(e) => setSerpapiKey(e.target.value)}
        />
      </div>

      {/* Tools */}
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-2">Tools</label>
        <div className="space-y-1.5">
          {AVAILABLE_TOOLS.map((tool) => (
            <label key={tool.id} className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
              <input
                type="checkbox"
                checked={enabledTools.has(tool.id)}
                onChange={() => toggleTool(tool.id)}
                className="rounded"
              />
              {tool.label}
            </label>
          ))}
        </div>
      </div>

      <button
        type="button"
        className="text-sm text-blue-600 hover:underline"
        onClick={() => setShowAdvanced(!showAdvanced)}
      >
        {showAdvanced ? 'Hide' : 'Show'} Advanced Options
      </button>

      {showAdvanced && (
        <div className="space-y-3 pl-2 border-l-2 border-gray-200">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Model</label>
            <input
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              value={model}
              onChange={(e) => setModel(e.target.value)}
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Num Results</label>
              <input
                type="number"
                min={1}
                max={20}
                className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                value={numResults}
                onChange={(e) => setNumResults(Number(e.target.value))}
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Max Iterations</label>
              <input
                type="number"
                min={1}
                max={10}
                className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                value={maxIterations}
                onChange={(e) => setMaxIterations(Number(e.target.value))}
              />
            </div>
          </div>
          <label className="flex items-center gap-2 text-sm text-gray-700">
            <input
              type="checkbox"
              checked={skipClarification}
              onChange={(e) => setSkipClarification(e.target.checked)}
              className="rounded"
            />
            Skip Clarification
          </label>
        </div>
      )}

      {error && <p className="text-sm text-red-600">{error}</p>}

      <button
        type="submit"
        disabled={loading}
        className="w-full rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
      >
        {loading ? 'Starting...' : 'Start Research'}
      </button>
    </form>
  );
}
