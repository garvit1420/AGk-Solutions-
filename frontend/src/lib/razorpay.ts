/** Opens Razorpay's checkout popup for an order the server created. */

export interface CheckoutOrder {
  key_id: string
  order_id: string
  amount: number
  currency: string
}

export interface CheckoutResult {
  razorpay_order_id: string
  razorpay_payment_id: string
  razorpay_signature: string
}

interface RazorpayInstance {
  open: () => void
  on: (event: string, handler: (response: { error?: { description?: string } }) => void) => void
}
type RazorpayCtor = new (options: Record<string, unknown>) => RazorpayInstance

const SCRIPT_URL = 'https://checkout.razorpay.com/v1/checkout.js'

function loadScript(): Promise<RazorpayCtor> {
  const existing = (window as unknown as { Razorpay?: RazorpayCtor }).Razorpay
  if (existing) return Promise.resolve(existing)
  return new Promise((resolve, reject) => {
    const tag = document.createElement('script')
    tag.src = SCRIPT_URL
    tag.onload = () => {
      const ctor = (window as unknown as { Razorpay?: RazorpayCtor }).Razorpay
      if (ctor) resolve(ctor)
      else reject(new Error('The payment window could not be loaded.'))
    }
    tag.onerror = () => reject(new Error('The payment window could not be loaded. Check your connection.'))
    document.head.appendChild(tag)
  })
}

export async function openCheckout(order: CheckoutOrder, description: string): Promise<CheckoutResult> {
  const Razorpay = await loadScript()
  return new Promise((resolve, reject) => {
    const checkout = new Razorpay({
      key: order.key_id,
      order_id: order.order_id,
      amount: order.amount,
      currency: order.currency,
      name: 'College fees',
      description,
      handler: (response: CheckoutResult) => resolve(response),
      modal: { ondismiss: () => reject(new Error('Payment cancelled. You have not been charged.')) },
    })
    checkout.on('payment.failed', (response) =>
      reject(new Error(response.error?.description ?? 'The payment failed. You have not been charged.')),
    )
    checkout.open()
  })
}
