import { Component, type ErrorInfo, type ReactNode } from 'react';

interface State {
  error: Error | null;
}

/** A malformed live feed must degrade one panel, never blank the whole dashboard. */
export class ErrorBoundary extends Component<{ children: ReactNode; label?: string }, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Dashboard panel crashed', this.props.label ?? '', error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
          <p className="font-semibold">{this.props.label ?? 'This panel'} failed to render.</p>
          <p className="mt-1 text-xs text-rose-300/80">{this.state.error.message}</p>
          <button
            type="button"
            className="mt-3 rounded-md border border-rose-400/40 px-3 py-1 text-xs hover:bg-rose-500/20"
            onClick={() => this.setState({ error: null })}
          >
            Retry
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
