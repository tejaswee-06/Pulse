import { Wordmark } from '../graphics/PulseMark'
import { scrollToTarget } from '../lib/scroll'

export default function Footer() {
  const go = (to) => (e) => {
    e.preventDefault()
    scrollToTarget(to)
  }
  return (
    <footer className="footer" data-theme="dark">
      <div className="footer__top">
        <div>
          <Wordmark />
          <p className="footer__promise">
            Understand your business. <em>Make smarter moves.</em> Know what really works.
          </p>
        </div>
        <nav className="footer__links" aria-label="Footer">
          <a href="#top" onClick={go('top')}>Home</a>
          <a href="#how" onClick={go('how')}>How it works</a>
          <a href="#business" onClick={go('business')}>For businesses</a>
          <a href="#start" onClick={go('start')}>Get started</a>
          <a href="/app">Your shop</a>
        </nav>
      </div>
      <p className="footer__note">
        Figures in the animated story above are illustrative. Figures in the app come from the PULSE backend and are labelled DEMO (synthetic) or REAL. PULSE never starts a campaign without the merchant&apos;s approval, never holds merchant funds and is not affiliated with or endorsed by Paytm.
      </p>
      <p className="footer__small">© 2026 PULSE · Built for independent merchants</p>
    </footer>
  )
}
