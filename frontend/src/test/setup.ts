/**
 * Test setup.
 *
 * Testing Library's automatic cleanup registers itself against a global `afterEach`,
 * which does not exist when `globals: false`. Without this, the DOM accumulates across
 * tests in a file and queries start matching elements from previous renders.
 */
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

afterEach(() => {
  cleanup()
})
