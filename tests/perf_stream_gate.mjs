// SPDX-License-Identifier: AGPL-3.0-only
// Requires Node 22+ and a dedicated Chromium target started with
// --remote-debugging-port=9236 at http://127.0.0.1:7860/.

const debugPort = Number(process.argv[2] || 9236)
const appUrl = process.argv[3] || 'http://127.0.0.1:7860/'
const targets = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json()
const target = targets.find(item => item.type === 'page' && item.url.startsWith(appUrl))
if (!target) throw new Error(`RP Arena target not found at ${appUrl}`)

const socket = new WebSocket(target.webSocketDebuggerUrl)
await new Promise((resolve, reject) => {
  socket.addEventListener('open', resolve, {once: true})
  socket.addEventListener('error', reject, {once: true})
})

let nextId = 1
const pending = new Map()
const events = new Map()

socket.addEventListener('message', event => {
  const message = JSON.parse(String(event.data))
  if (message.id) {
    const waiter = pending.get(message.id)
    if (!waiter) return
    pending.delete(message.id)
    if (message.error) waiter.reject(new Error(`${waiter.method}: ${message.error.message}`))
    else waiter.resolve(message.result)
    return
  }
  for (const listener of events.get(message.method) || []) listener(message.params)
})

function send(method, params = {}) {
  const id = nextId++
  return new Promise((resolve, reject) => {
    pending.set(id, {resolve, reject, method})
    socket.send(JSON.stringify({id, method, params}))
  })
}

function once(method, timeoutMs = 15000) {
  return new Promise((resolve, reject) => {
    const listeners = events.get(method) || new Set()
    events.set(method, listeners)
    const timer = setTimeout(() => {
      listeners.delete(done)
      reject(new Error(`Timed out waiting for ${method}`))
    }, timeoutMs)
    function done(params) {
      clearTimeout(timer)
      listeners.delete(done)
      resolve(params)
    }
    listeners.add(done)
  })
}

async function evaluate(expression) {
  const result = await send('Runtime.evaluate', {
    expression,
    awaitPromise: true,
    returnByValue: true,
    userGesture: true,
  })
  if (result.exceptionDetails) {
    throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text)
  }
  return result.result.value
}

async function reload() {
  const loaded = once('Page.loadEventFired')
  await send('Page.reload')
  await loaded
  await evaluate(`new Promise((resolve, reject) => {
    const started = performance.now()
    const timer = setInterval(() => {
      if (document.querySelector('.card .send-button')) {
        clearInterval(timer)
        resolve(true)
      } else if (performance.now() - started > 10000) {
        clearInterval(timer)
        reject(new Error('UI ready timeout'))
      }
    }, 20)
  })`)
  await new Promise(resolve => setTimeout(resolve, 100))
}

function asMap(result) {
  return Object.fromEntries(result.metrics.map(metric => [metric.name, metric.value]))
}

async function runVisualLayoutGate() {
  await send('Emulation.setDeviceMetricsOverride', {
    width: 1920,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  })
  await reload()
  const result = await evaluate(`(() => {
    const grid = document.querySelector('#grid')
    const gridRect = grid.getBoundingClientRect()
    const gridStyle = getComputedStyle(grid)
    const contentLeft = gridRect.left + parseFloat(gridStyle.paddingLeft)
    const contentRight = gridRect.right - parseFloat(gridStyle.paddingRight)
    const topRect = document.querySelector('.top-dock').getBoundingClientRect()
    const bottomRect = document.querySelector('.broadcast-dock').getBoundingClientRect()
    const root = getComputedStyle(document.documentElement)
    return {
      topLeftError: Math.abs(topRect.left - contentLeft),
      topRightError: Math.abs(topRect.right - contentRight),
      bottomLeftError: Math.abs(bottomRect.left - contentLeft),
      bottomRightError: Math.abs(bottomRect.right - contentRight),
      radiusControl: root.getPropertyValue('--radius-control').trim(),
      radiusCard: root.getPropertyValue('--radius-card').trim(),
      radiusShell: root.getPropertyValue('--radius-shell').trim(),
      radiusPopover: root.getPropertyValue('--radius-popover').trim(),
      buttonRadius: getComputedStyle(document.querySelector('.top-actions button')).borderRadius,
    }
  })()`)
  const expandedDock = await evaluate(`new Promise(resolve => {
    const input = document.querySelector('.broadcast-dock textarea')
    input.value = Array.from({length: 10}, (_, index) => '群发栏高度门禁 ' + index).join('\\n')
    input.dispatchEvent(new Event('input', {bubbles: true}))
    requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(() => {
      const grid = document.querySelector('#grid')
      const dock = document.querySelector('.broadcast-dock')
      const dockRect = dock.getBoundingClientRect()
      const bottomGap = innerHeight - dockRect.bottom
      const gridPaddingBottom = parseFloat(getComputedStyle(grid).paddingBottom)
      resolve({
        dockContentClearance: gridPaddingBottom - dockRect.height - bottomGap,
        expandedDockHeight: dockRect.height,
        gridPaddingBottom,
      })
    })))
  })`)
  await send('Emulation.setDeviceMetricsOverride', {
    width: 1440,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  })
  await reload()
  return {...result, ...expandedDock}
}

async function runBroadcastFrameGate() {
  const fake = await evaluate(`(() => {
    const original = window.fetch.bind(window)
    const unit = '**群发流** 三卡并发性能门禁，包含 \`code\` 与标点。\\n\\n'
    const chunks = 120
    window.__broadcastGate = {completed: 0}
    window.fetch = (input, init = {}) => {
      const rawUrl = typeof input === 'string' ? input : input?.url || ''
      const url = new URL(rawUrl, location.href)
      if (url.pathname !== '/api/send') return original(input, init)
      const encoder = new TextEncoder()
      let sent = 0
      let allText = ''
      const started = performance.now()
      return Promise.resolve(new Response(new ReadableStream({
        start(controller) {
          const timer = setInterval(() => {
            if (sent < chunks) {
              allText += unit
              controller.enqueue(encoder.encode('data: ' + JSON.stringify({t: 'd', text: unit}) + '\\n\\n'))
              sent += 1
              return
            }
            clearInterval(timer)
            controller.enqueue(encoder.encode('data: ' + JSON.stringify({
              t: 'done',
              message: {role: 'assistant', content: allText, meta: {ms: performance.now() - started}},
            }) + '\\n\\n'))
            controller.close()
            window.__broadcastGate.completed += 1
          }, 8)
        },
      }), {status: 200, headers: {'Content-Type': 'text/event-stream'}}))
    }
    return {chunks, totalCharsPerCard: unit.length * chunks}
  })()`)
  await send('Emulation.setCPUThrottlingRate', {rate: 4})
  await evaluate(`(() => {
    window.__broadcastFrameGaps = []
    window.__broadcastFrameDone = false
    let last = performance.now()
    const tick = now => {
      window.__broadcastFrameGaps.push(now - last)
      last = now
      if (!window.__broadcastFrameDone) requestAnimationFrame(tick)
    }
    requestAnimationFrame(tick)
  })()`)
  const before = asMap(await send('Performance.getMetrics'))
  await evaluate(`(() => {
    const input = document.querySelector('.broadcast-dock textarea')
    input.value = '三卡群发性能门禁'
    input.dispatchEvent(new Event('input', {bubbles: true}))
    document.querySelector('.broadcast-dock button').click()
  })()`)
  await evaluate(`new Promise((resolve, reject) => {
    const started = performance.now()
    const timer = setInterval(() => {
      if (window.__broadcastGate.completed === 3 && !document.querySelector('.card .live')) {
        clearInterval(timer)
        resolve()
      } else if (performance.now() - started > 30000) {
        clearInterval(timer)
        reject(new Error('broadcast frame gate timeout'))
      }
    }, 20)
  })`)
  const after = asMap(await send('Performance.getMetrics'))
  const runtime = await evaluate(`(() => {
    window.__broadcastFrameDone = true
    const gaps = window.__broadcastFrameGaps.slice().sort((a, b) => a - b)
    const finalBubbles = [...document.querySelectorAll('.card')].map(card => (
      [...card.querySelectorAll('.hist > .a:not(.err):not(.live)')].at(-1)
    ))
    return {
      frameP95: gaps[Math.min(gaps.length - 1, Math.floor(gaps.length * .95))] || 0,
      frameMax: gaps.at(-1) || 0,
      frameSampleCount: gaps.length,
      renderedStrongCount: finalBubbles.reduce((total, bubble) => total + (bubble?.querySelectorAll('strong').length || 0), 0),
      renderedCodeCount: finalBubbles.reduce((total, bubble) => total + (bubble?.querySelectorAll('code').length || 0), 0),
      liveCount: document.querySelectorAll('.card .live').length,
      cardCount: document.querySelectorAll('.card').length,
    }
  })()`)
  await send('Emulation.setCPUThrottlingRate', {rate: 1})
  return {
    ...fake,
    taskMs: Math.round(((after.TaskDuration || 0) - (before.TaskDuration || 0)) * 1000),
    layoutCount: Math.round((after.LayoutCount || 0) - (before.LayoutCount || 0)),
    frameP95: Math.round(runtime.frameP95 * 10) / 10,
    frameMax: Math.round(runtime.frameMax * 10) / 10,
    frameSampleCount: runtime.frameSampleCount,
    renderedStrongCount: runtime.renderedStrongCount,
    renderedCodeCount: runtime.renderedCodeCount,
    liveCount: runtime.liveCount,
    cardCount: runtime.cardCount,
  }
}

async function runHistoryAppendGate() {
  await evaluate(`(() => {
    const original = window.fetch.bind(window)
    window.__appendGateDone = false
    window.fetch = (input, init = {}) => {
      const rawUrl = typeof input === 'string' ? input : input?.url || ''
      const url = new URL(rawUrl, location.href)
      if (url.pathname !== '/api/send') return original(input, init)
      const encoder = new TextEncoder()
      return Promise.resolve(new Response(new ReadableStream({
        start(controller) {
          setTimeout(() => {
            controller.enqueue(encoder.encode('data: ' + JSON.stringify({
              t: 'done',
              message: {role: 'assistant', content: '历史追加锚点门禁'},
            }) + '\\n\\n'))
            controller.close()
            window.__appendGateDone = true
          }, 250)
        },
      }), {status: 200, headers: {'Content-Type': 'text/event-stream'}}))
    }
  })()`)
  return evaluate(`new Promise((resolve, reject) => {
    const card = document.querySelector('.card')
    const history = card.querySelector('.hist')
    const input = card.querySelector('textarea')
    input.value = '历史追加锚点门禁'
    input.dispatchEvent(new Event('input', {bubbles: true}))
    card.querySelector('.send-button').click()
    const started = performance.now()
    const waitForLive = setInterval(() => {
      if (card.querySelector('.live')) {
        clearInterval(waitForLive)
        history.scrollTop = 0
        history.dispatchEvent(new Event('scroll'))
        const anchor = [...history.querySelectorAll(':scope > .u, :scope > .a')][10]
        const anchorText = anchor.textContent
        const beforeTop = anchor.getBoundingClientRect().top
        const hiddenBefore = Number(history.querySelector('.history-load-older').textContent.match(/\\d+/)?.[0] || 0)
        const waitForDone = setInterval(() => {
          if (window.__appendGateDone && !card.querySelector('.live')) {
            clearInterval(waitForDone)
            requestAnimationFrame(() => {
              const matching = [...history.querySelectorAll(':scope > .u, :scope > .a')]
                .find(bubble => bubble.textContent === anchorText)
              const hiddenAfter = Number(history.querySelector('.history-load-older').textContent.match(/\\d+/)?.[0] || 0)
              resolve({
                hiddenBefore,
                hiddenAfter,
                anchorPresent: Boolean(matching),
                anchorError: matching ? Math.abs(matching.getBoundingClientRect().top - beforeTop) : null,
              })
            })
          } else if (performance.now() - started > 5000) {
            clearInterval(waitForDone)
            reject(new Error('history append completion timeout'))
          }
        }, 20)
      } else if (performance.now() - started > 2000) {
        clearInterval(waitForLive)
        reject(new Error('history append live timeout'))
      }
    }, 20)
  })`)
}

async function runHistoryWindowGate() {
  const injected = await send('Page.addScriptToEvaluateOnNewDocument', {
    source: `(() => {
      const original = window.fetch.bind(window)
      const messages = Array.from({length: 200}, (_, index) => ({
        role: index % 2 ? 'assistant' : 'user',
        content: index % 2
          ? '**合成历史** ' + index + '，包含 \`code\`。'
          : '合成用户消息 ' + index,
      }))
      window.fetch = async (input, init = {}) => {
        const rawUrl = typeof input === 'string' ? input : input?.url || ''
        const url = new URL(rawUrl, location.href)
        const response = await original(input, init)
        if (url.pathname !== '/api/sessions' || (init.method || 'GET').toUpperCase() !== 'GET') {
          return response
        }
        const sessions = await response.json()
        const cards = sessions.length
          ? sessions.slice(0, 3)
          : [{id: 'history-gate', channel: '', model: '', prompt: '', params: {}}]
        return new Response(JSON.stringify(cards.map(card => ({...card, messages}))), {
          status: response.status,
          headers: {'Content-Type': 'application/json'},
        })
      }
    })()`,
  })
  try {
    await reload()
    const history = await evaluate(`new Promise(resolve => {
      const history = document.querySelector('.card .hist')
      const initialCount = history.querySelectorAll(':scope > .u, :scope > .a').length
      const initialDomNodes = document.querySelectorAll('*').length
      const loadButton = history.querySelector('.history-load-older')
      if (!loadButton) {
        resolve({
          initialCount,
          afterLoadCount: initialCount,
          anchorError: null,
          initialDomNodes,
          loadButton: false,
        })
        return
      }
      history.scrollTop = 0
      const beforeHeight = history.scrollHeight
      const beforeTop = history.scrollTop
      loadButton.click()
      requestAnimationFrame(() => requestAnimationFrame(() => {
        const afterHeight = history.scrollHeight
        const afterTop = history.scrollTop
        resolve({
          initialCount,
          afterLoadCount: history.querySelectorAll(':scope > .u, :scope > .a').length,
          anchorError: Math.abs((afterTop - beforeTop) - (afterHeight - beforeHeight)),
          initialDomNodes,
          loadButton: true,
        })
      }))
    })`)
    const append = await runHistoryAppendGate()
    // Isolate the concurrency measurement from the 160-message expansion above.
    await reload()
    const broadcast = await runBroadcastFrameGate()
    return {history, append, broadcast}
  } finally {
    await send('Page.removeScriptToEvaluateOnNewDocument', {
      identifier: injected.identifier,
    })
    await reload()
  }
}

async function runGate() {
  await send('Page.enable')
  await send('Runtime.enable')
  await send('Performance.enable')
  await send('Emulation.setDeviceMetricsOverride', {
    width: 1440,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  })
  await send('Emulation.setCPUThrottlingRate', {rate: 1})
  await reload()
  const visualLayout = await runVisualLayoutGate()
  const syntheticGates = await runHistoryWindowGate()
  const historyWindow = syntheticGates.history
  const historyAppend = syntheticGates.append
  const broadcast = syntheticGates.broadcast

  const fake = await evaluate(`(() => {
    const original = window.fetch.bind(window)
    const unit = '**流式段落** 这是用于前端性能门禁的文字，包含 \`code\` 与标点。\\n\\n'
    const chunks = 240
    const interval = 8
    window.__gate = {completed: 0, duration: 0, requests: 0}
    window.fetch = (input, init = {}) => {
      const rawUrl = typeof input === 'string' ? input : input?.url || ''
      const url = new URL(rawUrl, location.href)
      if (url.pathname !== '/api/send') return original(input, init)
      const requestNumber = ++window.__gate.requests
      const encoder = new TextEncoder()
      let sent = 0
      let allText = ''
      const started = performance.now()
      return Promise.resolve(new Response(new ReadableStream({
        start(controller) {
          if (requestNumber === 2) {
            const marker = '上一轮残影标记'
            controller.enqueue(encoder.encode('data: ' + JSON.stringify({t: 'd', text: marker}) + '\\n\\n'))
            setTimeout(() => {
              controller.enqueue(encoder.encode('data: ' + JSON.stringify({
                t: 'done',
                message: {role: 'assistant', content: marker, meta: {ms: performance.now() - started}},
              }) + '\\n\\n'))
              controller.close()
              window.__gate.completed += 1
            }, 350)
            return
          }
          if (requestNumber > 2) {
            setTimeout(() => {
              controller.enqueue(encoder.encode('data: ' + JSON.stringify({
                t: 'done',
                message: {role: 'assistant', content: '', meta: {ms: performance.now() - started}},
              }) + '\\n\\n'))
              controller.close()
              window.__gate.completed += 1
            }, 250)
            return
          }
          const timer = setInterval(() => {
            if (sent < chunks) {
              allText += unit
              controller.enqueue(encoder.encode('data: ' + JSON.stringify({t: 'd', text: unit}) + '\\n\\n'))
              sent += 1
              return
            }
            clearInterval(timer)
            controller.enqueue(encoder.encode('data: ' + JSON.stringify({
              t: 'done',
              message: {role: 'assistant', content: allText, meta: {ms: performance.now() - started}},
            }) + '\\n\\n'))
            controller.close()
            window.__gate.completed += 1
            window.__gate.duration = performance.now() - started
          }, interval)
        },
      }), {status: 200, headers: {'Content-Type': 'text/event-stream'}}))
    }
    return {chunkChars: unit.length, totalChars: unit.length * chunks}
  })()`)

  await send('Emulation.setCPUThrottlingRate', {rate: 4})
  await evaluate(`(() => {
    window.__frameGaps = []
    window.__frameDone = false
    let last = performance.now()
    const tick = now => {
      window.__frameGaps.push(now - last)
      last = now
      if (!window.__frameDone) requestAnimationFrame(tick)
    }
    requestAnimationFrame(tick)
  })()`)

  const before = asMap(await send('Performance.getMetrics'))
  await evaluate(`(() => {
    const history = document.querySelector('.card .hist')
    history.style.paddingBottom = '1200px'
    history.scrollTop = 0
    history.dispatchEvent(new Event('scroll'))
    const input = document.querySelector('.card textarea')
    input.value = '性能门禁'
    input.dispatchEvent(new Event('input', {bubbles: true}))
    document.querySelector('.card .send-button').click()
  })()`)
  const followDistance = await evaluate(`new Promise(resolve => {
    requestAnimationFrame(() => requestAnimationFrame(() => {
      const history = document.querySelector('.card .hist')
      const distance = history.scrollHeight - history.scrollTop - history.clientHeight
      history.style.paddingBottom = ''
      resolve(distance)
    }))
  })`)
  await evaluate(`new Promise((resolve, reject) => {
    const started = performance.now()
    const timer = setInterval(() => {
      if (window.__gate.completed >= 1 && !document.querySelector('.card .live')) {
        clearInterval(timer)
        resolve()
      } else if (performance.now() - started > 30000) {
        clearInterval(timer)
        reject(new Error('stream gate timeout'))
      }
    }, 20)
  })`)
  const after = asMap(await send('Performance.getMetrics'))
  const runtime = await evaluate(`(() => {
    window.__frameDone = true
    const gaps = window.__frameGaps.slice().sort((a, b) => a - b)
    const assistantBubbles = [...document.querySelectorAll('.card .hist > .a:not(.err):not(.live)')]
    const finalBubble = assistantBubbles.at(-1)
    return {
      streamMs: window.__gate.duration,
      frameP95: gaps[Math.min(gaps.length - 1, Math.floor(gaps.length * .95))] || 0,
      frameMax: gaps.at(-1) || 0,
      frameSampleCount: gaps.length,
      renderedStrongCount: finalBubble?.querySelectorAll('strong').length || 0,
      renderedCodeCount: finalBubble?.querySelectorAll('code').length || 0,
      liveCount: document.querySelectorAll('.card .live').length,
      cardCount: document.querySelectorAll('.card').length,
    }
  })()`)
  const staleStreamText = await evaluate(`new Promise((resolve, reject) => {
    const card = document.querySelector('.card')
    const input = document.querySelector('.card textarea')
    let primed = false
    let followupStarted = false
    const timeout = setTimeout(() => {
      observer.disconnect()
      reject(new Error('stale stream probe timeout'))
    }, 5000)
    const finish = value => {
      clearTimeout(timeout)
      observer.disconnect()
      resolve(value)
    }
    const observer = new MutationObserver(() => {
      const live = card.querySelector('.live .markdown')
      if (!primed && live?.textContent?.includes('上一轮残影标记')) primed = true
      if (primed && !followupStarted && !live && window.__gate.completed >= 2) {
        followupStarted = true
        input.value = '跨轮残影门禁'
        input.dispatchEvent(new Event('input', {bubbles: true}))
        card.querySelector('.send-button').click()
        return
      }
      if (followupStarted && live) finish(live.textContent || '')
    })
    observer.observe(card, {childList: true, subtree: true})
    input.value = '残影预备轮'
    input.dispatchEvent(new Event('input', {bubbles: true}))
    card.querySelector('.send-button').click()
  })`)
  await evaluate(`new Promise((resolve, reject) => {
    const started = performance.now()
    const timer = setInterval(() => {
      if (window.__gate.completed >= 3 && !document.querySelector('.card .live')) {
        clearInterval(timer)
        resolve()
      } else if (performance.now() - started > 5000) {
        clearInterval(timer)
        reject(new Error('stale stream cleanup timeout'))
      }
    }, 20)
  })`)

  return {
    ...fake,
    streamMs: Math.round(runtime.streamMs),
    taskMs: Math.round(((after.TaskDuration || 0) - (before.TaskDuration || 0)) * 1000),
    layoutMs: Math.round(((after.LayoutDuration || 0) - (before.LayoutDuration || 0)) * 1000),
    layoutCount: Math.round((after.LayoutCount || 0) - (before.LayoutCount || 0)),
    recalcStyleCount: Math.round((after.RecalcStyleCount || 0) - (before.RecalcStyleCount || 0)),
    frameP95: Math.round(runtime.frameP95 * 10) / 10,
    frameMax: Math.round(runtime.frameMax * 10) / 10,
    frameSampleCount: runtime.frameSampleCount,
    renderedStrongCount: runtime.renderedStrongCount,
    renderedCodeCount: runtime.renderedCodeCount,
    liveCount: runtime.liveCount,
    cardCount: runtime.cardCount,
    followDistance: Math.round(followDistance),
    staleStreamTextLength: staleStreamText.length,
    historyInitialCount: historyWindow.initialCount,
    historyAfterLoadCount: historyWindow.afterLoadCount,
    historyAnchorError: historyWindow.anchorError,
    historyInitialDomNodes: historyWindow.initialDomNodes,
    historyLoadButton: historyWindow.loadButton,
    historyAppendHiddenBefore: historyAppend.hiddenBefore,
    historyAppendHiddenAfter: historyAppend.hiddenAfter,
    historyAppendAnchorPresent: historyAppend.anchorPresent,
    historyAppendAnchorError: historyAppend.anchorError,
    broadcastFrameP95: broadcast.frameP95,
    broadcastFrameMax: broadcast.frameMax,
    broadcastFrameSampleCount: broadcast.frameSampleCount,
    broadcastTaskMs: broadcast.taskMs,
    broadcastLayoutCount: broadcast.layoutCount,
    broadcastCardCount: broadcast.cardCount,
    broadcastRenderedStrongCount: broadcast.renderedStrongCount,
    broadcastRenderedCodeCount: broadcast.renderedCodeCount,
    broadcastLiveCount: broadcast.liveCount,
    ...visualLayout,
  }
}

let passed = false
try {
  const result = await runGate()
  passed = (
    result.layoutCount <= 80
    && result.taskMs <= 2000
    && result.totalChars === 9360
    && result.frameP95 <= 50
    && result.frameSampleCount >= 30
    && result.renderedStrongCount === 240
    && result.renderedCodeCount === 240
    && result.liveCount === 0
    && result.followDistance <= 2
    && result.staleStreamTextLength === 0
    && result.historyInitialCount === 80
    && result.historyAfterLoadCount === 160
    && result.historyAnchorError <= 2
    && result.historyLoadButton
    && result.historyAppendHiddenBefore === 40
    && result.historyAppendHiddenAfter === 40
    && result.historyAppendAnchorPresent
    && result.historyAppendAnchorError <= 2
    && result.topLeftError <= 1
    && result.topRightError <= 1
    && result.bottomLeftError <= 1
    && result.bottomRightError <= 1
    && result.dockContentClearance >= 28
    && result.radiusControl === '10px'
    && result.radiusCard === '16px'
    && result.radiusShell === '18px'
    && result.radiusPopover === '14px'
    && result.buttonRadius === '10px'
    && result.broadcastFrameP95 <= 50
    && result.broadcastFrameSampleCount >= 30
    && result.broadcastCardCount === 3
    && result.broadcastRenderedStrongCount === 360
    && result.broadcastRenderedCodeCount === 360
    && result.broadcastLiveCount === 0
  )
  console.log(JSON.stringify({
    passed,
    limits: {
      layoutCount: 80,
      taskMs: 2000,
      totalChars: 9360,
      frameP95: 50,
      frameSampleCount: 30,
      followDistance: 2,
      staleStreamTextLength: 0,
      historyInitialCount: 80,
      historyAfterLoadCount: 160,
      historyAnchorError: 2,
      historyAppendHiddenCount: 40,
      historyAppendAnchorError: 2,
      dockAlignmentError: 1,
      dockContentClearance: 28,
      radiusControl: '10px',
      radiusCard: '16px',
      radiusShell: '18px',
      radiusPopover: '14px',
      buttonRadius: '10px',
      broadcastFrameP95: 50,
      broadcastFrameSampleCount: 30,
      broadcastCardCount: 3,
      broadcastRenderedStrongCount: 360,
      broadcastRenderedCodeCount: 360,
      broadcastLiveCount: 0,
    },
    result,
  }, null, 2))
} finally {
  try { await send('Emulation.setCPUThrottlingRate', {rate: 1}) } catch {}
  try { await send('Emulation.clearDeviceMetricsOverride') } catch {}
  try { await reload() } catch {}
  socket.close()
}

if (!passed) process.exitCode = 1
