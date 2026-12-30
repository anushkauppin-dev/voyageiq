/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_BACKEND_PUBLIC_URL?: string;
  readonly VITE_ROUTE_TIMEOUT_MS?: string;
  readonly VITE_PROXY_TARGET?: string;
  readonly VITE_PLACE_SEARCH_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

