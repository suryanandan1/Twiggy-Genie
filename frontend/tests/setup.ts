// Runs before every test file.
import '@testing-library/jest-dom/vitest' // adds matchers like toBeInTheDocument()

import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

afterEach(() => {
  cleanup() // unmount anything rendered by the test
  vi.unstubAllGlobals() // undo vi.stubGlobal('fetch', ...)
  vi.restoreAllMocks()
})
