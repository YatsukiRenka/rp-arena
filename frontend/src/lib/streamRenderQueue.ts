// SPDX-License-Identifier: AGPL-3.0-only

export type StreamRenderJob = () => void

const jobs = new Set<StreamRenderJob>()
let renderFrame: number | undefined

function queueNextJobAfterScrollFrame(): void {
  renderFrame = window.requestAnimationFrame(() => {
    renderFrame = window.requestAnimationFrame(flushNextJob)
  })
}

function flushNextJob(): void {
  renderFrame = undefined
  const job = jobs.values().next().value as StreamRenderJob | undefined
  if (!job) return
  jobs.delete(job)
  job()
  // SessionCard schedules its sticky-bottom write on the next frame.
  // Leave that frame to scrolling before committing another card's Markdown.
  if (jobs.size) queueNextJobAfterScrollFrame()
}

export function queueStreamRender(job: StreamRenderJob): void {
  jobs.add(job)
  if (renderFrame === undefined) {
    renderFrame = window.requestAnimationFrame(flushNextJob)
  }
}

export function cancelStreamRender(job: StreamRenderJob): void {
  jobs.delete(job)
  if (!jobs.size && renderFrame !== undefined) {
    window.cancelAnimationFrame(renderFrame)
    renderFrame = undefined
  }
}
