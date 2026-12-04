/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL of tools/dashboard_api.py. Empty: same origin (the Vite dev proxy forwards /api). */
  readonly VITE_API_BASE_URL?: string;
}
