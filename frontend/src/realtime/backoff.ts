export const BACKOFF_BASE_MS = 1000;
export const BACKOFF_MAX_MS = 30000;

export function backoffDelay(attempt: number): number {
  const safeAttempt = Math.max(1, attempt);
  const delay = BACKOFF_BASE_MS * Math.pow(2, safeAttempt - 1);
  return Math.min(delay, BACKOFF_MAX_MS);
}