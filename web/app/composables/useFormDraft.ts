/**
 * Persist one open form as a local draft and restore it later.
 * `restore(key)` starts tracking, `stop()` stops without deleting the draft,
 * `clear()` deletes it (use after a successful save).
 */
export function useFormDraft<T extends object>(form: Ref<T>) {
  const activeKey = ref('')

  watch(form, value => {
    if (!activeKey.value) return
    try {
      localStorage.setItem(activeKey.value, JSON.stringify(value))
    } catch { /* private mode or quota: the form still works */ }
  }, { deep: true })

  function restore(key: string): boolean {
    activeKey.value = key
    try {
      const raw = localStorage.getItem(key)
      if (!raw) return false
      const saved: unknown = JSON.parse(raw)
      if (!saved || typeof saved !== 'object' || Array.isArray(saved)) return false
      Object.assign(form.value, saved)
      return true
    } catch {
      return false
    }
  }

  function stop() {
    activeKey.value = ''
  }

  function clear() {
    if (activeKey.value) {
      try { localStorage.removeItem(activeKey.value) } catch { /* ignore */ }
    }
    activeKey.value = ''
  }

  return { restore, stop, clear, activeKey }
}
