import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { CommandPalette } from './CommandPalette'

describe('CommandPalette', () => {
  it('filters commands and executes the selected item on click', () => {
    const onNew = vi.fn()
    const onProviders = vi.fn()
    const onClose = vi.fn()

    render(
      <CommandPalette
        open={true}
        onClose={onClose}
        items={[
          { id: 'new', label: 'New chat', group: 'Actions', action: onNew },
          { id: 'prov', label: 'Open Providers', group: 'Navigate', action: onProviders },
        ]}
      />,
    )

    const input = screen.getByLabelText('Search commands and conversations')
    fireEvent.change(input, { target: { value: 'prov' } })

    expect(screen.queryByText('New chat')).toBeNull()
    fireEvent.click(screen.getByText('Open Providers'))

    expect(onClose).toHaveBeenCalledTimes(1)
    expect(onProviders).toHaveBeenCalledTimes(1)
    expect(onNew).not.toHaveBeenCalled()
  })

  it('supports keyboard navigation and Enter execution', () => {
    const first = vi.fn()
    const second = vi.fn()
    const onClose = vi.fn()

    render(
      <CommandPalette
        open={true}
        onClose={onClose}
        items={[
          { id: '1', label: 'First action', group: 'Actions', action: first },
          { id: '2', label: 'Second action', group: 'Actions', action: second },
        ]}
      />,
    )

    const input = screen.getByLabelText('Search commands and conversations')
    fireEvent.keyDown(input, { key: 'ArrowDown' })
    fireEvent.keyDown(input, { key: 'Enter' })

    expect(second).toHaveBeenCalledTimes(1)
    expect(first).not.toHaveBeenCalled()
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})
