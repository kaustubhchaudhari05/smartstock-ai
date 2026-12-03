import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as service from '../../services/purchaseOrderService'
import type { PurchaseOrderDetail } from '../../types/purchaseOrder'
import PurchaseOrderModal from './PurchaseOrderModal'

vi.mock('../../services/purchaseOrderService')

function order(overrides: Partial<PurchaseOrderDetail> = {}): PurchaseOrderDetail {
  return {
    id: 7,
    po_number: 'PO-2026-00007',
    supplier_id: 1,
    supplier_name: 'Acme Peripherals',
    status: 'DRAFT',
    // Deliberately not 120 x 8.50: the modal must show the backend's figures, never its own sums.
    total_amount: '1234567.50',
    item_count: 1,
    created_at: '2026-12-01T10:00:00Z',
    approved_at: null,
    supplier: { id: 1, name: 'Acme Peripherals', email: 'orders@acme.example', phone: null, lead_time_days: 7 },
    items: [
      {
        id: 1, product_id: 3, product_sku: 'WM-001', product_name: 'Wireless Mouse', quantity: 120,
        unit_price: '8.50', total_price: '1020.00', recommendation_id: 5,
      },
    ],
    status_history: [
      { from_status: null, to_status: 'DRAFT', changed_by: null, comment: null, created_at: '2026-12-01T10:00:00Z' },
    ],
    ...overrides,
  }
}

const approved = order({
  status: 'APPROVED',
  approved_at: '2026-12-02T09:00:00Z',
  status_history: [
    ...order().status_history,
    { from_status: 'DRAFT', to_status: 'APPROVED', changed_by: 'Priya Shah', comment: 'Urgent',
      created_at: '2026-12-02T09:00:00Z' },
  ],
})

function renderModal() {
  const onChanged = vi.fn()
  const onClose = vi.fn()
  render(<PurchaseOrderModal orderId={7} onClose={onClose} onChanged={onChanged} />)
  return { onChanged, onClose, user: userEvent.setup() }
}

beforeEach(() => {
  vi.mocked(service.getPurchaseOrder).mockResolvedValue(order())
})

describe('PurchaseOrderModal', () => {
  it('shows the order with the totals computed by the backend', async () => {
    renderModal()
    expect(await screen.findByRole('heading', { name: 'PO-2026-00007' })).toBeInTheDocument()
    expect(screen.getAllByText('₹12,34,567.50').length).toBeGreaterThan(0)
    const row = screen.getByRole('row', { name: /Wireless Mouse/ })
    expect(within(row).getByText('₹1,020.00')).toBeInTheDocument()
    expect(within(row).getByText(/from AI recommendation #5/)).toBeInTheDocument()
    expect(screen.getByText('orders@acme.example')).toBeInTheDocument()
    expect(service.getPurchaseOrder).toHaveBeenCalledWith(7)
  })

  it('approves with the trimmed approver name and comment, then reloads the order', async () => {
    vi.mocked(service.approvePurchaseOrder).mockResolvedValue(approved)
    const { user, onChanged } = renderModal()
    await user.type(await screen.findByLabelText('Your name (approver)'), '  Priya Shah ')
    await user.type(screen.getByLabelText('Comment (optional)'), 'Urgent')
    vi.mocked(service.getPurchaseOrder).mockResolvedValue(approved)
    await user.click(screen.getByRole('button', { name: 'Approve ₹12,34,567.50' }))

    expect(service.approvePurchaseOrder).toHaveBeenCalledWith(7, 'Priya Shah', 'Urgent')
    expect(onChanged).toHaveBeenCalledTimes(1)
    expect(await screen.findByText('Approved', { selector: '.badge' })).toBeInTheDocument()
    expect(screen.getByText(/by Priya Shah/)).toBeInTheDocument()
    // decided orders have no decision form any more
    expect(screen.queryByLabelText('Your name (approver)')).not.toBeInTheDocument()
    // the name is remembered for the next decision in this browser
    expect(window.localStorage.getItem('smartstock.approverName')).toBe('Priya Shah')
  })

  it("shows the backend's refusal and changes nothing", async () => {
    vi.mocked(service.approvePurchaseOrder).mockRejectedValue(
      new ApiError(403, 'You are not authorised to approve purchase orders'),
    )
    const { user, onChanged } = renderModal()
    await user.type(await screen.findByLabelText('Your name (approver)'), 'Someone Else')
    await user.click(screen.getByRole('button', { name: /^Approve/ }))

    expect(await screen.findByRole('alert')).toHaveTextContent('You are not authorised to approve purchase orders')
    expect(onChanged).not.toHaveBeenCalled()
    expect(window.localStorage.getItem('smartstock.approverName')).toBeNull()
    expect(screen.getByLabelText('Your name (approver)')).toHaveValue('Someone Else') // form kept for a retry
  })

  it('rejecting requires a reason and sends it', async () => {
    vi.mocked(service.rejectPurchaseOrder).mockResolvedValue(order({ status: 'REJECTED' }))
    const { user } = renderModal()
    await user.click(await screen.findByLabelText('Reject'))
    const reason = screen.getByLabelText('Reason for rejecting')
    expect(reason).toBeRequired()
    await user.type(screen.getByLabelText('Your name (approver)'), 'Raj Patel')
    await user.click(screen.getByRole('button', { name: 'Reject order' }))
    expect(service.rejectPurchaseOrder).not.toHaveBeenCalled() // browser validation blocks an empty reason

    await user.type(reason, 'Supplier price too high')
    await user.click(screen.getByRole('button', { name: 'Reject order' }))
    expect(service.rejectPurchaseOrder).toHaveBeenCalledWith(7, 'Raj Patel', 'Supplier price too high')
    expect(service.approvePurchaseOrder).not.toHaveBeenCalled()
  })

  it('offers no decision for an order that was already decided', async () => {
    vi.mocked(service.getPurchaseOrder).mockResolvedValue(approved)
    renderModal()
    expect(await screen.findByText('Approved', { selector: '.badge' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Approve/ })).not.toBeInTheDocument()
    expect(screen.getByText('Close', { selector: '.modal-footer button' })).toBeInTheDocument()
  })

  it('shows a load error with a retry', async () => {
    vi.mocked(service.getPurchaseOrder)
      .mockRejectedValueOnce(new ApiError(404, 'Purchase order 7 not found'))
      .mockResolvedValueOnce(order())
    const { user } = renderModal()
    expect(await screen.findByText('Purchase order 7 not found')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('heading', { name: 'PO-2026-00007' })).toBeInTheDocument()
  })
})
