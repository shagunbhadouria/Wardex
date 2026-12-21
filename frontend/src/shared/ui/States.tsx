import React from "react";

export function LoadingState({ label = "Loading" }: { label?: string }): React.ReactElement {
  return (
    <div className="flex items-center justify-center py-8 text-muted text-sm">
      <span className="animate-pulse">{label}…</span>
    </div>
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }): React.ReactElement {
  return (
    <div className="flex flex-col items-center justify-center py-8 text-center">
      <p className="text-muted text-sm">{title}</p>
      {hint && <p className="text-muted text-xs mt-1">{hint}</p>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }): React.ReactElement {
  return (
    <div className="flex flex-col items-center justify-center py-8 text-center">
      <p className="text-flare text-sm">{message}</p>
      {onRetry && (
        <button
          type="button"
          className="mt-3 text-xs text-mint border border-mint rounded-card px-3 py-1"
          onClick={onRetry}
        >
          Retry
        </button>
      )}
    </div>
  );
}