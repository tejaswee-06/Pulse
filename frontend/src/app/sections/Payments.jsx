import { useEffect, useRef, useState } from 'react'
import QRCode from 'qrcode'
import { api, subscribePayments } from '../api'
import { humanCode, rupees, statusOf, when } from '../format'
import { refreshAll, useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip, Empty, ErrorState, Loading, PaymentChip, SectionHead } from '../ui/kit'

const FILTERS = [
  ['ALL', 'All'], ['SUCCESS', 'Successful'], ['PENDING', 'Pending'], ['FAILED', 'Failed'],
  ['REFUNDED', 'Refunded'], ['UNMATCHED', 'Unmatched'],
]

function loadPaytmScript(src) {
  return new Promise((resolve, reject) => {
    if (window.Paytm?.CheckoutJS) return resolve(window.Paytm)
    const s = document.createElement('script')
    s.src = src
    s.crossOrigin = 'anonymous'
    s.onload = () => (window.Paytm?.CheckoutJS ? window.Paytm.CheckoutJS.onLoad(() => resolve(window.Paytm)) : reject(new Error('Paytm checkout did not load')))
    s.onerror = () => reject(new Error('Could not load Paytm checkout'))
    document.body.appendChild(s)
  })
}

export function DemoPay() {
  const [amount, setAmount] = useState(450)
  const [outcome, setOutcome] = useState('SUCCESS')
  const [tx, setTx] = useState(null)
  const [err, setErr] = useState(null)
  const go = async () => {
    setErr(null)
    try {
      setTx(await api.demoSimulatePayment({ amount_paise: Math.round(+amount * 100), simulate_outcome: outcome }))
      refreshAll()
    } catch (e) { setErr(e) }
  }
  const verify = async () => {
    try {
      setTx(await api.demoVerifyPayment(tx.id))
      refreshAll()
    } catch (e) { setErr(e) }
  }
  return (
    <Card className="pc-paybox">
      <h3 className="pc-card__title">Take a payment <Chip tone="warn">SIMULATED</Chip></h3>
      <p className="pc-fine">Demo shops use a simulated provider. No real money moves.</p>
      <div className="pc-row">
        <label className="pc-field"><span>Amount ₹</span><input type="number" min={1} value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
        <label className="pc-field"><span>Provider will say</span>
          <select value={outcome} onChange={(e) => setOutcome(e.target.value)}><option value="SUCCESS">Success</option><option value="FAILED">Failure</option><option value="PENDING">Still pending</option></select></label>
      </div>
      <button className="pc-btn is-primary" onClick={go}>Start payment</button>
      {tx && (
        <div className="pc-paystate">
          <PaymentChip status={tx.status} /> {tx.customer_status === 'UNMATCHED_CUSTOMER' && <Chip>Unmatched customer</Chip>}
          {tx.status === 'PENDING' && <button className="pc-btn is-small" onClick={verify}>Ask provider for status</button>}
        </div>
      )}
      <ErrorState error={err} />
    </Card>
  )
}

export function PaytmPay() {
  const [amount, setAmount] = useState('')
  const [ref, setRef] = useState('')
  const [order, setOrder] = useState(null)
  const [status, setStatus] = useState(null)
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const poll = useRef(null)
  useEffect(() => () => clearTimeout(poll.current), [])

  const check = async (id, n = 0) => {
    try {
      const o = await api.verifyOrder(id)
      const st = o.display_status || o.payment_status || o.status
      setStatus(st)
      if (['PENDING', 'CREATED', 'INITIATED', 'UNKNOWN'].includes(st) && n < 20) poll.current = setTimeout(() => check(id, n + 1), 3000 + n * 1000)
      else refreshAll()
    } catch (e) { setErr(e) }
  }
  const pay = async () => {
    setBusy(true)
    setErr(null)
    setStatus(null)
    try {
      const o = await api.createOrder({ amount_paise: Math.round(+amount * 100), external_order_ref: ref || undefined })
      setOrder(o)
      const Paytm = await loadPaytmScript(o.checkout_script_url)
      await Paytm.CheckoutJS.init({
        root: '', flow: 'DEFAULT',
        data: { orderId: o.order_id, token: o.txn_token, tokenType: 'TXN_TOKEN', amount: (o.amount_paise / 100).toFixed(2) },
        handler: {
          notifyMerchant: () => {},
          // The browser result is NOT trusted. We only ask our server to verify with Paytm.
          transactionStatus: () => { Paytm.CheckoutJS.close(); check(o.order_id) },
        },
      })
      Paytm.CheckoutJS.invoke()
    } catch (e) {
      setErr(e)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card className="pc-paybox">
      <h3 className="pc-card__title">Take a payment with <span className="pc-paytm">Paytm</span></h3>
      <div className="pc-row">
        <label className="pc-field"><span>Amount ₹</span><input type="number" min={1} step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
        <label className="pc-field"><span>Invoice no. (optional)</span><input value={ref} maxLength={100} onChange={(e) => setRef(e.target.value)} /></label>
      </div>
      <button className="pc-btn is-primary" disabled={busy || !(+amount > 0)} onClick={pay}>{busy ? 'Opening Paytm…' : 'Pay with Paytm'}</button>
      {order && (
        <div className="pc-paystate">
          <Chip tone={order.environment_label === 'LIVE' ? 'ok' : 'info'}>{order.environment_label}</Chip> Order <span className="pc-mono">{order.order_id}</span>{' '}
          {status ? <PaymentChip status={status === 'PAID' ? 'SUCCESS' : status} /> : <Chip tone="wait">Waiting for Paytm</Chip>}
          <button className="pc-btn is-small" onClick={() => check(order.order_id)}>Check status</button>
        </div>
      )}
      <ErrorState error={err} />
      <p className="pc-fine">Needs an active Paytm PG connection (MID, key, callback URLs) on the server. Until then this shows a clear error, never a fake success.</p>
    </Card>
  )
}

export function StaticQr({ settings }) {
  const [src, setSrc] = useState(null)
  const vpa = settings?.upi_destination_vpa
  useEffect(() => {
    if (!vpa) return setSrc(null)
    const uri = `upi://pay?pa=${encodeURIComponent(vpa)}&pn=${encodeURIComponent(settings.display_name || 'Merchant')}&cu=INR`
    QRCode.toDataURL(uri, { margin: 1, width: 220, color: { dark: '#25251e', light: '#fffdf8' } }).then(setSrc).catch(() => setSrc(null))
  }, [vpa, settings?.display_name])
  return (
    <Card className="pc-qr">
      <h3 className="pc-card__title">Your UPI QR</h3>
      {!vpa ? <p className="pc-muted">Add your UPI ID in Settings to show a QR here.</p> : (
        <>
          {src && <img src={src} width={180} height={180} alt={`UPI QR for ${vpa}`} />}
          <p className="pc-mono">{vpa} {settings.upi_destination_verified ? <Chip tone="ok">verified</Chip> : <Chip tone="warn">not verified</Chip>}</p>
          <p className="pc-warnline">Payments to this QR are <strong>not tracked</strong> by PULSE unless your bank or PSP shares an authorised feed or statement.</p>
        </>
      )}
    </Card>
  )
}
