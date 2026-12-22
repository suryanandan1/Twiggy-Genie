/// <reference types="vite/client" />

// Only variables prefixed with VITE_ reach the browser bundle.
// NEVER put secrets (API keys, JWT secrets) in a VITE_ variable: everything
// in the bundle can be read by anyone who opens the site.
interface ImportMetaEnv {
  /** Base URL of the backend, e.g. http://localhost:8000 */
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
