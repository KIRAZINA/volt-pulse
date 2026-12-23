import { Component, Fragment, type ErrorInfo, type ReactNode } from 'react'
import { AlertTriangle, RefreshCw } from 'lucide-react'

interface ErrorBoundaryProps {
  children: ReactNode
  title: string
  message: string
  retryLabel: string
}

interface ErrorBoundaryState {
  hasError: boolean
  retryKey: number
}

/**
 * Last-resort UI guard for route-level lazy chunks. Keeps the sidebar and
 * header mounted if a chart chunk fails to load or throws while rendering.
 */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false, retryKey: 0 }

  static getDerivedStateFromError(): Partial<ErrorBoundaryState> {
    return { hasError: true }
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error('Route content failed to render:', error, errorInfo)
  }

  private handleRetry = () => {
    this.setState((state) => ({
      hasError: false,
      retryKey: state.retryKey + 1,
    }))
  }

  render() {
    if (this.state.hasError) {
      return (
        <section className="panel-state panel-state-error error-boundary" role="alert">
          <span className="panel-state-icon" aria-hidden="true">
            <AlertTriangle size={20} />
          </span>
          <strong>{this.props.title}</strong>
          <p>{this.props.message}</p>
          <button type="button" className="btn btn-secondary btn-sm" onClick={this.handleRetry}>
            <RefreshCw size={14} aria-hidden="true" />
            {this.props.retryLabel}
          </button>
        </section>
      )
    }

    return <Fragment key={this.state.retryKey}>{this.props.children}</Fragment>
  }
}
