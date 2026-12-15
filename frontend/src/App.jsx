import { useEffect } from 'react'
import { ScrollTrigger } from './lib/gsap'
import { initSmoothScroll } from './lib/scroll'
import { setUI } from './lib/store'
import Navbar from './components/Navbar'
import ScrollProgress from './components/ScrollProgress'
import Cursor from './components/Cursor'
import Footer from './components/Footer'
import Hero from './scenes/Hero'
import BusinessReality from './scenes/BusinessReality'
import CustomerIntelligence from './scenes/CustomerIntelligence'
import Campaigns from './scenes/Campaigns'
import Results from './scenes/Results'
import InteractiveExperience from './scenes/InteractiveExperience'
import FinalReveal from './scenes/FinalReveal'

export default function App() {
  useEffect(() => {
    const stop = initSmoothScroll()

    // Nav colour + scene counter follow whichever section sits under the nav bar.
    const triggers = [...document.querySelectorAll('[data-theme][data-scene], .footer')].map((el) =>
      ScrollTrigger.create({
        trigger: el.parentElement?.classList.contains('pin-spacer') ? el.parentElement : el,
        start: 'top 40px',
        end: 'bottom 40px',
        onToggle: (s) => s.isActive && setUI({ theme: el.dataset.theme, scene: +(el.dataset.scene || 8) }),
      })
    )

    const refresh = () => {
      ScrollTrigger.sort()
      ScrollTrigger.refresh()
    }
    document.fonts?.ready.then(refresh)
    window.addEventListener('load', refresh)
    return () => {
      stop()
      triggers.forEach((t) => t.kill())
      window.removeEventListener('load', refresh)
    }
  }, [])

  return (
    <>
      <a className="skip-link" href="#reality">
        Skip to content
      </a>
      <Cursor />
      <Navbar />
      <ScrollProgress />
      <main>
        <Hero />
        <BusinessReality />
        <CustomerIntelligence />
        <Campaigns />
        <Results />
        <InteractiveExperience />
        <FinalReveal />
      </main>
      <Footer />
      <div className="grain" aria-hidden="true" />
    </>
  )
}
