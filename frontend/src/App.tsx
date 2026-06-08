import { Outlet } from 'react-router-dom';

export default function App() {
  return (
    <div className="h-screen flex flex-col bg-gray-50 text-gray-900">
      <header className="shrink-0 bg-white border-b border-gray-200 px-6 py-3 flex items-center gap-4">
        <h1 className="text-lg font-semibold tracking-tight">Deep Research Agent</h1>
      </header>
      <main className="flex-1 overflow-hidden">
        <Outlet />
      </main>
    </div>
  );
}
