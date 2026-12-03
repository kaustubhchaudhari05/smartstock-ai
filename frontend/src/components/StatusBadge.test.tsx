import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import StatusBadge from './StatusBadge'

describe('StatusBadge', () => {
  it.each([
    ['inventory', 'HEALTHY', 'Healthy', 'text-bg-success'],
    ['inventory', 'OUT_OF_STOCK', 'Out of stock', 'text-bg-danger'],
    ['inventory', 'STOCKOUT_RISK', 'Stockout risk', 'text-bg-warning'],
    ['severity', 'CRITICAL', 'Critical', 'text-bg-danger'],
    ['purchaseOrder', 'APPROVED', 'Approved', 'text-bg-success'],
    ['purchaseOrder', 'REJECTED', 'Rejected', 'text-bg-danger'],
    // the same word can have a different colour in another vocabulary
    ['recommendationStatus', 'REJECTED', 'Rejected', 'text-bg-secondary'],
  ] as const)('%s %s', (kind, value, label, colour) => {
    render(<StatusBadge kind={kind} value={value} />)
    expect(screen.getByText(label)).toHaveClass('badge', colour)
  })

  it('adds a prefix', () => {
    render(<StatusBadge kind="risk" value="HIGH" prefix="Risk" />)
    expect(screen.getByText('Risk: High')).toHaveClass('text-bg-warning')
  })

  it('shows unknown values in a neutral colour instead of failing', () => {
    render(<StatusBadge kind="trend" value="SOMETHING_NEW" />)
    expect(screen.getByText('Something new')).toHaveClass('text-bg-secondary')
  })
})
