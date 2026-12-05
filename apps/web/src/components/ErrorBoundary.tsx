import { Component, type ReactNode } from "react";

interface Props {
  /** Shown instead of the crashed part of the page; gets a retry callback. */
  fallback: (retry: () => void) => ReactNode;
  children: ReactNode;
}

/** Catches a crash while drawing part of the page, so the rest of the app keeps working (instead of a blank page). */
export class ErrorBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  componentDidCatch(error: unknown): void {
    console.error("Ellanga: part of the page failed to draw", error);
  }

  render(): ReactNode {
    return this.state.failed ? this.props.fallback(() => this.setState({ failed: false })) : this.props.children;
  }
}
