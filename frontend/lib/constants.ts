/** How often to poll GET /visits/{id}/status, in milliseconds. */
export const POLL_INTERVAL_MS = 15_000;

/**
 * How often to poll the reception queue dashboard, in milliseconds.
 * Shorter than the patient-facing interval — reception staff need
 * fresher updates to manage the queue effectively.
 */
export const RECEPTION_POLL_INTERVAL_MS = 10_000;

/**
 * How many consecutive poll failures before we show a persistent error
 * to the patient instead of silently retrying.
 */
export const MAX_CONSECUTIVE_POLL_FAILURES = 3;
