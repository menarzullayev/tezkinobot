import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach } from 'vitest'

// sessionStorage is available in jsdom; clear between tests so token helpers stay isolated.
beforeEach(() => {
    sessionStorage.clear()
})

afterEach(() => {
    cleanup()
})
