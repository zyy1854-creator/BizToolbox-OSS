import decode from 'jsqr'
self.onmessage = ({ data: { pixels, width, height } }) => {
  const result = decode(pixels, width, height)
  self.postMessage(result?.data || '')
}
