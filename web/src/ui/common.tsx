import type { ReactNode } from "react";

export function ErrorNote({ message, onClose }: { message: string; onClose?: () => void }) {
  if (!message) return null;
  return (
    <div className="error-note" role="alert">
      <span>{message}</span>
      {onClose && (
        <button className="btn btn-small" onClick={onClose}>
          Dismiss
        </button>
      )}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

const STATUS_LABEL: Record<string, string> = {
  online: "Online",
  busy: "Busy",
  idle: "Idle",
  offline: "Offline",
  running: "Running",
  pending: "Queued",
  done: "Done",
  failed: "Failed",
};

export function StatusBadge({ status }: { status: string }) {
  return <span className={`badge badge-${status}`}>{STATUS_LABEL[status] || status}</span>;
}
