// Runs before every test file.
import '@testing-library/jest-dom/vitest' // adds matchers like toBeInTheDocument()

import { cleanup, configure } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// `findBy…` waits this long. A page's code is loaded when it is first opened,
// which takes a moment on a slow computer.
configure({ asyncUtilTimeout: 5000 })

// jsdom has no layout, so it cannot scroll.
window.scrollTo = () => undefined

afterEach(() => {
  cleanup() // unmount anything rendered by the test
  vi.useRealTimers()
  vi.unstubAllGlobals() // undo vi.stubGlobal('fetch', ...)
  vi.restoreAllMocks()
})
