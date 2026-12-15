import { useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'

/**
 * Asks before leaving a page with unsaved work: closing or reloading the tab, or clicking a link to another page.
 * The browser's Back button is not covered: the app uses BrowserRouter, which has no way to hold it.
 * `ask` resolves to true when leaving is fine.
 */
export default function useLeaveGuard(active, ask) {
  const navigate = useNavigate()
  const askRef = useRef(ask)
  askRef.current = ask

  useEffect(() => {
    if (!active) return undefined
    const onUnload = (e) => { e.preventDefault(); e.returnValue = '' }
    const onClick = (e) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
      const link = e.target.closest?.('a[href]')
      if (!link || link.target === '_blank' || link.hasAttribute('download')) return
      const url = new URL(link.href, window.location.href)
      if (url.origin !== window.location.origin || url.pathname === window.location.pathname) return
      e.preventDefault()
      e.stopPropagation()
      askRef.current().then((ok) => { if (ok) navigate(url.pathname + url.search + url.hash) })
    }
    window.addEventListener('beforeunload', onUnload)
    // Capture: before the router's own click handler.
    document.addEventListener('click', onClick, true)
    return () => {
      window.removeEventListener('beforeunload', onUnload)
      document.removeEventListener('click', onClick, true)
    }
  }, [active, navigate])
}
