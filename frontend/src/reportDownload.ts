import { fetchArtifact, type Artifact } from './api'

export async function downloadReport(run: string, kind: Artifact['kind'], other?: string) {
  const content = await fetchArtifact(run, kind, other)
  const url = URL.createObjectURL(content)
  try {
    const link = document.createElement('a')
    link.href = url
    link.download =
      `mortgage-portfolio-signals-${run.slice(0, 8)}${other ? '-vs-' + other.slice(0, 8) : ''}.${kind}`
    link.click()
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
}
