import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "./App";
import "./styles.css";

// Last-resort guard: a render crash (e.g. a hand-edited run JSON with missing
// fields) must never white-screen a judged demo — show what happened + recover.
class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  { error: Error | null }
> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div style={{ padding: "2rem", fontFamily: "system-ui, sans-serif", maxWidth: 640, margin: "0 auto" }}>
        <h1 style={{ fontSize: "1.2rem" }}>ARDEA hit a rendering error</h1>
        <pre style={{ whiteSpace: "pre-wrap", opacity: 0.75 }}>{String(this.state.error)}</pre>
        <button onClick={() => this.setState({ error: null })} style={{ padding: "0.4rem 1rem" }}>
          Try again
        </button>{" "}
        <button onClick={() => location.reload()} style={{ padding: "0.4rem 1rem" }}>
          Reload
        </button>
      </div>
    );
  }
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>,
);
