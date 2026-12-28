interface ImportMetaEnv {
  readonly VITE_LIVE_DRAFT_POLL_INTERVAL_MS?: string;
  /** V2.2: development preview identifier; absent in production builds, so no banner renders there. */
  readonly VITE_FBGM_ENV_LABEL?: string;
  readonly VITE_FBGM_SOURCE_MARKER?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
