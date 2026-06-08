import { useState, useRef, useEffect } from 'react';

interface Props {
  question: string;
  onSubmit: (response: string) => Promise<void>;
  loading?: boolean;
}

export default function ClarifyDialog({ question, onSubmit, loading }: Props) {
  const [response, setResponse] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    textareaRef.current?.focus();
  }, [question]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!response.trim() || submitting) return;
    setSubmitting(true);
    try {
      await onSubmit(response.trim());
      setResponse('');
    } finally {
      setSubmitting(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      handleSubmit(e as unknown as React.FormEvent);
    }
  };

  const busy = submitting || loading;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
      <div className="bg-white rounded-lg shadow-xl w-full max-w-lg mx-4 p-6">
        <h3 className="text-lg font-semibold text-gray-800 mb-2">Agent needs clarification</h3>
        <p className="text-sm text-gray-600 mb-4 whitespace-pre-wrap">{question}</p>

        <form onSubmit={handleSubmit}>
          <textarea
            ref={textareaRef}
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent resize-none"
            rows={4}
            placeholder="Type your answer..."
            value={response}
            onChange={(e) => setResponse(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={busy}
          />
          <p className="text-xs text-gray-400 mt-1">Ctrl+Enter to submit</p>

          <div className="flex justify-end mt-4">
            <button
              type="submit"
              disabled={!response.trim() || busy}
              className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              {busy ? 'Sending...' : 'Submit'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
