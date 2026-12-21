import React from "react";

export function IconLock({ open }: { open: boolean }): React.ReactElement {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.5">
      {open ? (
        <>
          <rect x="4" y="8" width="10" height="7" rx="1" />
          <path d="M6 8V5a3 3 0 0 1 6 0" />
        </>
      ) : (
        <>
          <rect x="4" y="8" width="10" height="7" rx="1" />
          <path d="M6 8V5a3 3 0 0 1 6 0v3" />
        </>
      )}
    </svg>
  );
}

export function IconDot({ color }: { color: string }): React.ReactElement {
  return (
    <svg width="10" height="10" viewBox="0 0 10 10">
      <circle cx="5" cy="5" r="4" fill={color} />
    </svg>
  );
}