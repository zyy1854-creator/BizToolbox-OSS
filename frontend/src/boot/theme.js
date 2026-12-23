// Apply before Vue and the stylesheet load. No inline script permission required.
;(() => {
  let preference
  try {
    preference = localStorage.getItem('biz-oss-theme')
  } catch {}
  const dark = preference === 'dark' || (preference !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches)
  const root = document.documentElement
  root.dataset.theme = dark ? 'dark' : 'light'
  root.classList.toggle('dark', dark)
  root.style.colorScheme = root.dataset.theme
})()
