// DEV ONLY until login exists (Step 8). The API treats every caller as "analyst-01".
// VITE_* values are public (they end up in the browser bundle): never put a secret here.
export const DEV_USER_ID: string = import.meta.env.VITE_DEV_USER_ID ?? "analyst-01";
