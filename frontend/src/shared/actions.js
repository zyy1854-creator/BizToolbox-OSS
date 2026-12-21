import { ElMessage } from 'element-plus'
export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制')
  } catch {
    ElMessage.error('无法使用剪贴板，请手动复制')
  }
}
export function downloadPNG(canvas) {
  canvas.toBlob((blob) => {
    if (!blob) return ElMessage.error('图片生成失败')
    const a = document.createElement('a')
    a.download = 'qrcode.png'
    a.href = URL.createObjectURL(blob)
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 30000)
  }, 'image/png')
}
