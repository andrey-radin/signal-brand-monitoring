type DraftState = 'saving' | 'saved' | 'error'

/**
 * Debounced autosave for reply drafts with a pending state and an unload guard.
 * `save` receives the topic key captured when the draft was queued, so switching
 * the project cannot send the draft to the wrong topic.
 */
export function useReplyDrafts(
  save: (url: string, reply: string, brand: string) => Promise<void>,
  delay = 800,
) {
  const timers = new Map<string, ReturnType<typeof setTimeout>>()
  const states = ref<Record<string, DraftState>>({})
  const pending = ref(new Set<string>())

  async function run(url: string, reply: string, brand: string) {
    try {
      await save(url, reply, brand)
      states.value[url] = 'saved'
    } catch {
      states.value[url] = 'error'
    } finally {
      pending.value.delete(url)
    }
  }

  function queue(url: string, reply: string, brand: string) {
    const timer = timers.get(url)
    if (timer) clearTimeout(timer)
    pending.value.add(url)
    states.value[url] = 'saving'
    timers.set(url, setTimeout(() => {
      timers.delete(url)
      void run(url, reply, brand)
    }, delay))
  }

  function flush(url: string, reply: string, brand: string) {
    const timer = timers.get(url)
    if (timer) {
      clearTimeout(timer)
      timers.delete(url)
    }
    pending.value.add(url)
    states.value[url] = 'saving'
    return run(url, reply, brand)
  }

  function warnBeforeUnload(event: BeforeUnloadEvent) {
    if (!pending.value.size) return
    event.preventDefault()
    event.returnValue = ''
  }

  onMounted(() => window.addEventListener('beforeunload', warnBeforeUnload))
  onUnmounted(() => {
    for (const timer of timers.values()) clearTimeout(timer)
    timers.clear()
    window.removeEventListener('beforeunload', warnBeforeUnload)
  })

  return { states, queue, flush }
}
