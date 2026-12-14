import { useEffect, useState } from 'react'

export type Page = 'create' | 'characters'

const readPage = (): Page => (window.location.hash === '#characters' ? 'characters' : 'create')

/** Which page the address asks for (#characters), so the browser's Back button works. */
export function usePage(): Page {
  const [page, setPage] = useState(readPage)
  useEffect(() => {
    const update = () => {
      setPage(readPage())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return page
}

export function openPage(page: Page) {
  window.location.hash = page
}
