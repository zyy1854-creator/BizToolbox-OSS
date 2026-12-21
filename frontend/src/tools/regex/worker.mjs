import { run } from './logic.mjs'
self.onmessage = ({ data }) => {
  try {
    self.postMessage({ result: run(data) })
  } catch (e) {
    self.postMessage({ error: e.message })
  }
}
