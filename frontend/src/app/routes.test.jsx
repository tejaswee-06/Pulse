import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import Dock, { DOCK } from './Dock'

afterEach(cleanup)

const at = (path) => render(
  <MemoryRouter initialEntries={[path]}>
    <Routes><Route path="/app/*" element={<Dock />} /></Routes>
  </MemoryRouter>,
)

describe('bottom dock', () => {
  it('links to every required separate page', () => {
    expect(DOCK.map((d) => d.to)).toEqual(['/app', '/app/customers', '/app/campaigns', '/app/monitor', '/app/results',
      '/app/payments', '/app/insights', '/app/settings'])
    at('/app')
    for (const d of DOCK) expect(screen.getAllByRole('link', { name: d.label })[0].getAttribute('href')).toBe(d.to)
  })
  it('highlights only the current page (Home is exact, sub-pages keep their parent active)', () => {
    at('/app/customers/CUST_1')
    const active = document.querySelectorAll('.pa-dock__bar .pa-dock__item.is-active')
    expect([...active].map((a) => a.textContent)).toEqual(['Customers'])
    expect(screen.getAllByRole('link', { name: 'Customers' })[0].getAttribute('aria-current')).toBe('page')
  })
  it('opens the "More" tray with the secondary pages', () => {
    at('/app/payments')
    expect(document.querySelector('.pa-dock__more').classList.contains('is-active')).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'More' }))
    const tray = document.querySelector('.pa-dock__tray')
    expect([...tray.querySelectorAll('a')].map((a) => a.textContent)).toEqual(['Monitor', 'Payments', 'Insights', 'Settings'])
  })
})
