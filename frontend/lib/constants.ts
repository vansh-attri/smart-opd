/** How often to poll GET /visits/{id}/status, in milliseconds. */
export const POLL_INTERVAL_MS = 15_000;

/**
 * How many consecutive poll failures before we show a persistent error
 * to the patient instead of silently retrying.
 */
export const MAX_CONSECUTIVE_POLL_FAILURES = 3;
