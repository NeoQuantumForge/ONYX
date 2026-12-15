import { Component, type ErrorInfo, type ReactNode } from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";

interface ErrorBoundaryProps {
  resetKey: string;
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string | null;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = {
    hasError: false,
    errorMessage: null,
  };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error.message || "Unexpected rendering error",
    };
  }

  componentDidUpdate(prevProps: ErrorBoundaryProps): void {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ hasError: false, errorMessage: null });
    }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("ONYX view error boundary caught exception:", error, info.componentStack);
  }

  render(): ReactNode {
    if (!this.state.hasError) {
      return this.props.children;
    }

    return (
      <div
        role="alert"
        data-testid="view-error-boundary"
        className="mx-auto max-w-2xl rounded-lg border border-rose-700/70 bg-rose-950/35 p-6 text-xs text-rose-100"
      >
        <div className="flex items-center gap-2 font-mono text-sm font-semibold text-rose-200">
          <AlertTriangle className="h-4 w-4 text-rose-400" />
          <span>Active Workspace View Interrupted</span>
        </div>
        <p className="mt-2 leading-relaxed text-rose-200/90">
          The active section encountered a client-side rendering error. The ONYX control plane,
          sidebar navigation, and Emergency Stop button remain unaffected.
        </p>
        {this.state.errorMessage && (
          <pre className="mt-3 overflow-auto rounded border border-rose-800/60 bg-slate-950/70 p-2.5 font-mono text-[11px] text-rose-200">
            {this.state.errorMessage}
          </pre>
        )}
        <div className="mt-4">
          <button
            type="button"
            onClick={() => this.setState({ hasError: false, errorMessage: null })}
            className="inline-flex items-center gap-1.5 rounded border border-rose-500/70 bg-rose-900/50 px-3 py-1.5 font-mono text-xs font-medium text-rose-100 hover:bg-rose-900"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reload Active View
          </button>
        </div>
      </div>
    );
  }
}
