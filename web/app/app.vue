<script setup lang="ts">
import { Activity, ArrowUpRight, BarChart3, Bell, Building2, ChevronLeft, ChevronRight, Download, History, Inbox, MessageSquare, Pencil, Plug, Plus, Radio, RefreshCw, Search, Square, X } from '@lucide/vue'

const labels = { news: 'СМИ', youtube: 'YouTube', vk: 'ВКонтакте', telegram: 'Telegram', dzen: 'Дзен', yandex: 'Яндекс.Карты', '2gis': '2ГИС', avito: 'Avito', rutube: 'Rutube', ok: 'Одноклассники', pikabu: 'Пикабу', tenchat: 'TenChat', habr: 'Хабр', otzovik: 'Отзовик', irecommend: 'IRecommend', yell: 'Yell', google_maps: 'Google Maps' }
type Platform = keyof typeof labels
type Topic = { brand: string; name: string; aliases: string[]; exclusions: string[]; enabled: boolean; minutes: number; platforms: Platform[]; running: boolean; total: number; automatic: boolean; next_due: number | null; scheduler_ok: boolean }
type Run = { platform: Platform; started: number; finished: number | null; added: number | null; error: string | null }
type Mention = { platform: Platform; source: string; title: string; url: string; published: string | null; found_at: string; matched_in: 'summary' | 'body' | 'page' | null; excerpt: string | null; hidden: boolean; sentiment: 'positive' | 'neutral' | 'negative' | null; sentiment_score: number | null; aspects: string[]; triage_status: string; triage_tags: string[]; triage_note: string; reply: string; reply_at: string | null }
const matchLabels = { summary: 'В анонсе', body: 'В тексте', page: 'На странице статьи' }
const sentimentLabels = { positive: 'Позитив', neutral: 'Нейтрально', negative: 'Негатив' }
const aspectLabels: Record<string, string> = { price: 'цена', quality: 'качество', delivery: 'доставка', staff: 'персонал', assortment: 'ассортимент', freshness: 'свежесть', service: 'сервис', taste: 'вкус' }
type Workspace = { runs: Run[]; mentions: Mention[]; total: number; hidden_total: number; sources: string[] }
type Analytics = { brand: string; name: string; days: number; date_field: 'found' | 'published'; include_hidden: boolean; total: number; hidden: number; undated: number; stories: number; by_platform: Record<string, number>; by_day: { day: string; platform: Platform; total: number; hidden: number }[]; top_sources: { domain: string; name: string; platform: Platform; mentions: number; hidden: number; last_found: string }[]; matched_in: Record<string, number>; excerpt_coverage: number; health: { platform: Platform; attempts: number; completed: number; ok: number; unfinished: number; added: number; last_finished: number | null; last_ok: number | null }[]; repeats: number }

const topics = ref<Topic[]>([])
const brand = ref('')
const current = computed(() => topics.value.find(t => t.brand === brand.value))
const data = ref<Workspace>()
const platform = ref('')
const source = ref('')
const search = ref('')
const sentiment = ref('')
const triageStatus = ref('')
const triageTag = ref('')
const day = ref('')
const matchedIn = ref('')
const showHidden = ref(false)
const hiding = ref('')
const triaging = ref<string[]>([])
const triageStates = ref<Record<string, 'saving' | 'saved' | 'error'>>({})
const triageLabels = { saving: 'Сохраняем…', saved: 'Сохранено', error: 'Не сохранено' }
function triageLabel(url: string) {
  const state = triageStates.value[url]
  return state ? triageLabels[state] : ''
}
const exporting = ref(false)
const actionError = ref('')
const feedError = ref('')
const feedLoading = ref(false)
const scheduleError = ref('')
const collectError = ref('')
const page = ref(0)
const stale = ref(false)
const undo = ref<{ brand: string; url: string; title: string } | null>(null)
let topicGeneration = 0
let undoTimer: ReturnType<typeof setTimeout>
type View = 'overview' | 'feed' | 'reviews' | 'publishers' | 'history' | 'analytics' | 'cards' | 'alerts' | 'compare' | 'connections'
const view = ref<View>('overview')
const VIEWS: View[] = ['overview', 'feed', 'reviews', 'publishers', 'history', 'analytics', 'cards', 'alerts', 'compare', 'connections']
const stats = ref<Analytics>()
const statsLoading = ref(false)
const statsError = ref('')
const statsDays = ref(30)
const statsDateField = ref<'found' | 'published'>('found')
const statsIncludeHidden = ref(true)
const dateFieldLabel = computed(() => statsDateField.value === 'published' ? 'публикации' : 'обнаружения')
const domain = ref('')
const urlParams = new URLSearchParams(location.search)
const comparison = ref<string[] | undefined>(urlParams.has('compare') ? urlParams.getAll('compare').filter(Boolean).slice(0, 6) : undefined)
function setComparison(keys: string[]) { comparison.value = [...keys] }
brand.value = urlParams.get('topic') || ''
platform.value = urlParams.get('platform') || ''
source.value = urlParams.get('source') || ''
domain.value = urlParams.get('domain') || ''
search.value = urlParams.get('q') || ''
sentiment.value = urlParams.get('sentiment') || ''
triageStatus.value = urlParams.get('status') || ''
triageTag.value = urlParams.get('tag') || ''
day.value = urlParams.get('day') || ''
matchedIn.value = urlParams.get('matched_in') || ''
showHidden.value = urlParams.get('hidden') === '1'
page.value = Math.max(0, Number(urlParams.get('page') || 0) || 0)
if ([7, 30, 90].includes(Number(urlParams.get('days')))) statsDays.value = Number(urlParams.get('days'))
if (urlParams.get('date') === 'published') statsDateField.value = 'published'
statsIncludeHidden.value = urlParams.get('without_hidden') !== '1'
const wantedView = urlParams.get('view')
if (VIEWS.includes(wantedView as View)) view.value = wantedView as View
const sectionTitles: Record<View, string> = { overview: 'Сводка', compare: 'Сравнение', feed: 'Упоминания', reviews: 'Отзывы', analytics: 'Аналитика', publishers: 'Источники', history: 'История сбора', cards: 'Карточки', alerts: 'Оповещения', connections: 'Подключения' }
const topTitle = computed(() => sectionTitles[view.value])
let restoring = false
let previousRoute = `${brand.value}:${view.value}`
function syncUrl(replace = false) {
  if (restoring) return
  const params = new URLSearchParams()
  if (brand.value) params.set('topic', brand.value)
  params.set('view', view.value)
  if (comparison.value) {
    if (!comparison.value.length) params.append('compare', '')
    for (const key of comparison.value) params.append('compare', key)
  }
  if (platform.value) params.set('platform', platform.value)
  if (source.value) params.set('source', source.value)
  if (domain.value) params.set('domain', domain.value)
  if (search.value) params.set('q', search.value)
  if (sentiment.value) params.set('sentiment', sentiment.value)
  if (triageStatus.value) params.set('status', triageStatus.value)
  if (triageTag.value) params.set('tag', triageTag.value)
  if (day.value) params.set('day', day.value)
  if (matchedIn.value) params.set('matched_in', matchedIn.value)
  if (showHidden.value) params.set('hidden', '1')
  if (page.value) params.set('page', String(page.value))
  if (statsDays.value !== 30) params.set('days', String(statsDays.value))
  if (statsDateField.value !== 'found') params.set('date', statsDateField.value)
  if (!statsIncludeHidden.value) params.set('without_hidden', '1')
  const route = `${brand.value}:${view.value}`
  const url = `${location.pathname}?${params}`
  if (url !== location.pathname + location.search) {
    if (!replace && ready.value && route !== previousRoute) history.pushState(null, '', url)
    else history.replaceState(null, '', url)
  }
  previousRoute = route
}
watch([brand, view, comparison, platform, source, domain, search, sentiment, triageStatus, triageTag, day, matchedIn, showHidden, page, statsDays, statsDateField, statsIncludeHidden], () => syncUrl())
async function applyUrl() {
  restoring = true
  ++request
  const params = new URLSearchParams(location.search)
  topicGeneration++
  comparison.value = params.has('compare') ? params.getAll('compare').filter(Boolean).slice(0, 6) : undefined
  platform.value = params.get('platform') || ''
  source.value = params.get('source') || ''
  domain.value = params.get('domain') || ''
  search.value = params.get('q') || ''
  sentiment.value = params.get('sentiment') || ''
  triageStatus.value = params.get('status') || ''
  triageTag.value = params.get('tag') || ''
  day.value = params.get('day') || ''
  matchedIn.value = params.get('matched_in') || ''
  showHidden.value = params.get('hidden') === '1'
  page.value = Math.max(0, Number(params.get('page') || 0) || 0)
  statsDays.value = [7, 30, 90].includes(Number(params.get('days'))) ? Number(params.get('days')) : 30
  statsDateField.value = params.get('date') === 'published' ? 'published' : 'found'
  statsIncludeHidden.value = params.get('without_hidden') !== '1'
  const topic = params.get('topic') || ''
  if (topic && topic !== brand.value && topics.value.some(t => t.brand === topic)) {
    brand.value = topic
    data.value = undefined
  }
  resetStats()
  const nextView = params.get('view')
  view.value = VIEWS.includes(nextView as View) ? nextView as View : 'overview'
  undo.value = null
  await nextTick()
  restoring = false
  syncUrl(true)
  void load()
  if (view.value === 'analytics') void loadStats()
}
type SavedView = { name: string; topic: string; view: View; comparison?: string[]; platform: string; source: string; domain?: string; q: string; sentiment: string; status?: string; tag?: string; hidden: boolean; page: number; days: number }
const savedViews = ref<SavedView[]>([])
try {
  const saved: unknown = JSON.parse(localStorage.getItem('signal.views.v1') || '[]')
  if (Array.isArray(saved)) savedViews.value = saved.filter(item => item && typeof item.name === 'string' && typeof item.topic === 'string' && item.view in sectionTitles)
} catch { savedViews.value = [] }
const viewName = ref('')
const activeView = ref('')
let applyingView = false
function persistViews() {
  try {
    localStorage.setItem('signal.views.v1', JSON.stringify(savedViews.value))
  } catch {
    actionError.value = 'Не удалось сохранить вид в браузере.'
  }
}
function snapshotView(name: string): SavedView {
  return { name, topic: brand.value, view: view.value, comparison: comparison.value ? [...comparison.value] : undefined, platform: platform.value, source: source.value,
    domain: domain.value, q: search.value, sentiment: sentiment.value, status: triageStatus.value, tag: triageTag.value, hidden: showHidden.value, page: page.value, days: statsDays.value }
}
function saveView() {
  const name = viewName.value.trim()
  if (!name) return
  if (savedViews.value.some(item => item.name === name) &&
      !confirm(`Вид «${name}» уже сохранён. Заменить его?`)) return
  savedViews.value = [...savedViews.value.filter(item => item.name !== name), snapshotView(name)]
  activeView.value = name
  viewName.value = ''
  persistViews()
}
async function applyView(name: string) {
  const saved = savedViews.value.find(item => item.name === name)
  if (!saved) return
  if (!topics.value.some(topic => topic.brand === saved.topic)) {
    actionError.value = 'Проект сохранённого вида больше не существует.'
    return
  }
  applyingView = true
  restoring = true
  topicGeneration++
  ++request
  activeView.value = name
  brand.value = saved.topic
  comparison.value = Array.isArray(saved.comparison) ? saved.comparison.filter(key => topics.value.some(topic => topic.brand === key)).slice(0, 6) : undefined
  view.value = saved.view
  platform.value = saved.platform
  source.value = saved.source || ''
  domain.value = saved.domain || ''
  search.value = saved.q || ''
  sentiment.value = saved.sentiment || ''
  triageStatus.value = saved.status || ''
  triageTag.value = saved.tag || ''
  showHidden.value = saved.hidden
  page.value = saved.page
  statsDays.value = saved.days
  data.value = undefined
  resetStats()
  undo.value = null
  await nextTick()
  restoring = false
  applyingView = false
  syncUrl()
  void load()
  if (saved.view === 'analytics') void loadStats()
}
function deleteView() {
  if (!activeView.value) return
  if (!confirm(`Удалить сохранённый вид «${activeView.value}»?`)) return
  savedViews.value = savedViews.value.filter(item => item.name !== activeView.value)
  activeView.value = ''
  persistViews()
}
watch([brand, view, platform, source, domain, search, sentiment, triageStatus, triageTag, showHidden], () => {
  if (!applyingView && activeView.value) activeView.value = ''
})
watch(view, async () => {
  await nextTick()
  document.querySelector('.sections a[aria-current=page]')?.scrollIntoView({ block: 'nearest', inline: 'center' })
})
const catalogVersion = ref(0)
const workspaceVersion = ref(0)
function showPublisher(host: string) {
  reset()
  domain.value = host
  platform.value = 'news'
  view.value = 'feed'
  data.value = undefined
  void load()
}
const ready = ref(false)
const wide = ref(true)
let wideQuery: MediaQueryList | undefined
const onWide = (event: MediaQueryListEvent) => wide.value = event.matches
const error = ref('')
const formError = ref('')
const dialog = ref<HTMLDialogElement>()
const editing = ref(false)
const saving = ref(false)
const submitting = ref(false)
const updating = ref(false)
const intervalMinutes = ref<number | string>(60)
watch(() => [current.value?.brand, current.value?.minutes] as const, ([key, minutes], previous) => {
  if (minutes && (key !== previous?.[0] || minutes !== previous?.[1])) intervalMinutes.value = minutes
})
const scheduleStatus = computed(() => {
  const topic = current.value
  if (!topic?.enabled) return 'Тема на паузе'
  if (!topic.automatic) return 'Автосбор выключен'
  if (!topic.scheduler_ok) return 'Сбой планировщика. Повторяем попытку…'
  if (topic.running) return 'Идёт проверка'
  return topic.next_due && topic.next_due * 1000 > Date.now()
    ? `Следующая проверка — ${date(topic.next_due)}` : 'Проверка в очереди'
})
const blank = () => ({ name: '', aliases: '', exclusions: '', platforms: ['news'] as Platform[], minutes: 60, enabled: true })
const form = ref(blank())
const topicDraft = useFormDraft(form)
const topicDraftRestored = ref(false)
const split = (s: string) => s.split(',').map(v => v.trim()).filter(Boolean)
const date = (value: number | string) => {
  const d = new Date(typeof value === 'number' ? value * 1000 : value)
  return isNaN(+d) ? String(value) : d.toLocaleString('ru-RU', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}
const last = (p: Platform) => data.value?.runs.find(r => r.platform === p)
function runError(message: string) {
  if (/timed?\s*out|timeout/i.test(message)) return 'Источник не ответил вовремя'
  if (/getaddrinfo|name resolution|name or service not known/i.test(message)) return 'Не удалось найти адрес источника'
  if (/unsupported sitemap/i.test(message)) return 'Не удалось прочитать карту сайта'
  if (/HTTP\s*(403|429)/i.test(message)) return 'Источник ограничил доступ'
  if (/ssl|certificate/i.test(message)) return 'Не удалось установить защищённое соединение'
  return 'Не удалось завершить проверку'
}
const status = (r?: Run) => !r ? 'Ещё не проверяли' : r.error ? runError(r.error)
  : !r.finished ? 'Проверка не завершена' : `Новых упоминаний: ${r.added}`

const now = ref(Date.now())
const localStart = ref(0)
let clock: ReturnType<typeof setInterval> | undefined
const collecting = computed(() => !!current.value?.running || submitting.value)
const cancelling = ref(false)
async function cancelRun() {
  if (!current.value?.running || cancelling.value) return
  cancelling.value = true
  collectError.value = ''
  try {
    await $fetch('/api/runs/cancel', { method: 'POST', query: { brand: brand.value } })
  } catch (e: any) {
    collectError.value = e?.data?.detail || 'Не удалось запросить остановку сбора.'
  } finally {
    cancelling.value = false
  }
}
watch(() => current.value?.running, running => {
  clearInterval(clock)
  if (running) clock = setInterval(() => now.value = Date.now(), 1000)
  else localStart.value = 0
}, { immediate: true })
const activeRuns = computed(() => (data.value?.runs || []).filter(r => r.finished === null))
const runningPlatforms = computed(() => activeRuns.value.map(r => labels[r.platform]).join(', '))
const startedAt = computed(() => activeRuns.value.length
  ? Math.min(...activeRuns.value.map(r => r.started)) : localStart.value)
const elapsed = computed(() => {
  if (!startedAt.value) return ''
  const total = Math.max(0, Math.floor(now.value / 1000) - startedAt.value)
  return total < 60 ? `${total} с` : `${Math.floor(total / 60)} мин ${total % 60} с`
})

let request = 0
async function load() {
  if (!brand.value) return
  const id = ++request
  feedLoading.value = true
  try {
    const result = await $fetch<Workspace>('/api/workspace', { query: {
      brand: brand.value, platform: platform.value || undefined, source: source.value,
      q: search.value, domain: domain.value, offset: page.value * 30, hidden: showHidden.value,
      sentiment: sentiment.value || undefined,
      status: triageStatus.value || undefined, tag: triageTag.value || undefined,
      day: day.value || undefined, date_field: statsDateField.value,
      matched_in: matchedIn.value || undefined,
    } })
    if (id === request) {
      data.value = result
      feedError.value = ''
      const lastPage = Math.max(0, Math.ceil(result.total / 30) - 1)
      if (page.value > lastPage) {
        page.value = lastPage
        return load()
      }
    }
  } catch {
    if (id === request) feedError.value = 'Не удалось загрузить ленту. Проверьте соединение и повторите попытку.'
  } finally {
    if (id === request) feedLoading.value = false
  }
}
const hasFilters = computed(() => !!(search.value || platform.value || source.value || domain.value ||
  sentiment.value || triageStatus.value || triageTag.value || day.value || matchedIn.value))
function resetFilters() {
  domain.value = platform.value = source.value = search.value = sentiment.value = triageStatus.value = triageTag.value = ''
  day.value = matchedIn.value = ''
  page.value = 0
}
function reset() {
  resetFilters()
  showHidden.value = false
}
async function setHidden(url: string, hidden: boolean, key = brand.value) {
  if (hiding.value) return false
  hiding.value = url
  actionError.value = ''
  try {
    await $fetch('/api/mentions/hidden', { method: 'PUT', body: { brand: key, url, hidden } })
    if (brand.value === key) await load()
    return true
  } catch (e: any) {
    if (brand.value === key) actionError.value = e?.data?.detail || 'Не удалось изменить видимость. Повторите попытку.'
    return false
  } finally {
    hiding.value = ''
  }
}
async function toggleHidden(m: Mention, index: number) {
  const key = brand.value
  const generation = topicGeneration
  const hide = !m.hidden
  const done = await setHidden(m.url, hide, key)
  if (!done || brand.value !== key || generation !== topicGeneration) return
  if (!hide) { undo.value = null; return }
  undo.value = { brand: key, url: m.url, title: m.title }
  startUndoTimer(8000)
  await nextTick()
  const buttons = document.querySelectorAll<HTMLButtonElement>('.content article .hide')
  ;(buttons[index] || buttons[index - 1] || document.querySelector<HTMLElement>('.sections a[aria-current=page]'))?.focus()
}
async function undoHide() {
  const item = undo.value
  if (!item) return
  clearTimeout(undoTimer)
  undo.value = null
  await setHidden(item.url, false, item.brand)
}
let undoRemaining = 8000
let undoStarted = 0
function startUndoTimer(milliseconds: number) {
  clearTimeout(undoTimer)
  undoRemaining = milliseconds
  undoStarted = Date.now()
  undoTimer = setTimeout(() => undo.value = null, milliseconds)
}
function pauseUndo() {
  if (!undo.value) return
  clearTimeout(undoTimer)
  undoRemaining = Math.max(0, undoRemaining - (Date.now() - undoStarted))
}
function resumeUndo() {
  if (undo.value) startUndoTimer(undoRemaining)
}
async function exportCsv() {
  if (!brand.value || exporting.value) return
  exporting.value = true
  actionError.value = ''
  const key = brand.value
  const name = current.value?.name || key
  const filters = { platform: platform.value, source: source.value, q: search.value,
    domain: domain.value, hidden: showHidden.value, sentiment: sentiment.value,
    status: triageStatus.value, tag: triageTag.value }
  try {
    const rows: Mention[] = []
    for (let offset = 0; ; offset += 100) {
      const result = await $fetch<Workspace>('/api/workspace', { query: {
        brand: key, platform: filters.platform || undefined, source: filters.source,
        q: filters.q, domain: filters.domain, offset, limit: 100, hidden: filters.hidden,
        sentiment: filters.sentiment || undefined, status: filters.status || undefined, tag: filters.tag || undefined,
      } })
      rows.push(...result.mentions)
      if (rows.length >= result.total || !result.mentions.length) break
    }
    const columns = ['platform', 'source', 'title', 'url', 'published', 'found_at', 'matched_in', 'excerpt', 'hidden'] as const
    const cell = (value: unknown) => `"${String(value ?? '').replaceAll('"', '""')}"`
    const csv = '\ufeff' + [columns.join(';'), ...rows.map(row => columns.map(key => cell(row[key])).join(';'))].join('\r\n')
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
    link.download = `signal-${name.replace(/[\\/:*?"<>|\s]+/g, '_')}-${new Date().toISOString().slice(0, 10)}.csv`
    link.click()
    URL.revokeObjectURL(link.href)
  } catch {
    actionError.value = 'Не удалось подготовить CSV. Повторите попытку.'
  } finally {
    exporting.value = false
  }
}
function sectionHref(value: View) {
  const params = new URLSearchParams(location.search)
  if (brand.value) params.set('topic', brand.value)
  else params.delete('topic')
  params.set('view', value)
  return `${location.pathname}?${params}`
}
function openSection(value: View) {
  if (value !== 'overview' && value !== 'connections' && !current.value) return
  if (value === 'analytics') { openAnalytics(); return }
  view.value = value
}
function select(key: string) {
  topicGeneration++
  brand.value = key
  view.value = 'feed'
  data.value = undefined
  undo.value = null
  clearTimeout(undoTimer)
  resetStats()
  reset()
  error.value = feedError.value = collectError.value = scheduleError.value = ''
  markShown()
  window.scrollTo({ top: 0 })
  void load()
}
let statsRequest = 0
let statsPending = 0
function resetStats() {
  ++statsRequest
  statsPending = 0
  stats.value = undefined
  statsLoading.value = false
  statsError.value = ''
}
async function loadStats() {
  if (!brand.value || view.value !== 'analytics' || statsPending) return
  const key = brand.value
  const id = ++statsRequest
  statsPending = id
  // Keep the current topic's figures visible during background polling.
  statsLoading.value = !stats.value
  statsError.value = ''
  try {
    const result = await $fetch<Analytics>('/api/analytics', { query: { brand: key, days: statsDays.value, date_field: statsDateField.value, include_hidden: statsIncludeHidden.value } })
    if (id === statsRequest && brand.value === key && view.value === 'analytics') {
      if (result.brand !== key) throw new Error('Unexpected analytics topic')
      stats.value = result
    }
  } catch {
    if (id === statsRequest && brand.value === key && view.value === 'analytics') {
      statsError.value = stats.value ? 'Не удалось обновить аналитику. Показаны предыдущие данные этого проекта.' : 'Не удалось загрузить аналитику.'
    }
  } finally {
    if (id === statsRequest && brand.value === key) {
      statsPending = 0
      statsLoading.value = false
    }
  }
}
function openAnalytics() {
  if (view.value !== 'analytics') resetStats()
  view.value = 'analytics'
  void loadStats()
}
watch([statsDays, statsDateField, statsIncludeHidden], () => {
  if (restoring) return
  if (view.value !== 'analytics') return
  resetStats()
  void loadStats()
})
function drillAnalytics(target: { hidden?: boolean; platform?: string; domain?: string; day?: string; matchedIn?: string } = {}) {
  reset()
  if (target.hidden) showHidden.value = true
  if (target.platform) platform.value = target.platform
  if (target.domain) domain.value = target.domain
  if (target.day) day.value = target.day
  if (target.matchedIn) matchedIn.value = target.matchedIn
  page.value = 0
  view.value = 'feed'
  data.value = undefined
  window.scrollTo({ top: 0 })
  void load()
}
const stalePlatforms = computed(() => {
  const topic = current.value
  if (!topic || !stats.value || stats.value.brand !== topic.brand) return []
  const health = new Map(stats.value.health.map(row => [row.platform, row]))
  const week = 7 * 86400
  return topic.platforms.filter(key => {
    const row = health.get(key)
    return !row?.last_ok || Date.now() / 1000 - row.last_ok > week
  }).map(key => labels[key])
})
const daily = computed(() => {
  const s = stats.value
  if (!s) return []
  const counts = new Map<string, number>()
  for (const point of s.by_day) counts.set(point.day, (counts.get(point.day) || 0) + point.total)
  const today = new Date()
  return Array.from({ length: s.days }, (_, index) => {
    const day = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() - (s.days - 1 - index)))
      .toISOString().slice(0, 10)
    return { day, total: counts.get(day) || 0 }
  })
})
const dailyMax = computed(() => Math.max(1, ...daily.value.map(point => point.total)))
let refreshId = 0
let shownSignature = ''
const signature = () => topics.value.map(t => `${t.brand}:${t.total}:${t.running}`).join('|')
function markShown() {
  shownSignature = signature()
  stale.value = false
}
async function refresh(reload = true) {
  const id = ++refreshId
  try {
    const result = await $fetch<Topic[]>('/api/topics')
    if (id !== refreshId) return
    topics.value = result
    if (view.value === 'publishers' && reload) catalogVersion.value++
    if ((!brand.value || !topics.value.some(t => t.brand === brand.value)) && topics.value[0]) {
      brand.value = topics.value[0].brand
      data.value = undefined
      resetStats()
      void load()
      if (view.value === 'analytics') void loadStats()
      markShown()
    }
    else if (reload || (!data.value && !feedLoading.value)) {
      await load()
      if (view.value === 'analytics') await loadStats()
      markShown()
    } else if (shownSignature && signature() !== shownSignature) stale.value = true
  } catch {
    if (id === refreshId) error.value = 'Нет связи с сервером. Проверьте подключение.'
  } finally {
    ready.value = true
  }
}
async function reloadWorkspace() {
  await refresh(true)
  workspaceVersion.value++
}
async function saveTriage(m: Mention) {
  const key = brand.value
  const pendingKey = `${key}:${m.url}`
  if (triaging.value.includes(pendingKey)) return
  triaging.value.push(pendingKey)
  triageStates.value[m.url] = 'saving'
  try {
    const result = await $fetch<{ status: string; tags: string[]; note: string }>('/api/triage', {
      method: 'PUT', query: { brand: key },
      body: { url: m.url, status: m.triage_status, tags: m.triage_tags, note: m.triage_note },
    })
    m.triage_status = result.status
    m.triage_tags = result.tags
    m.triage_note = result.note
    triageStates.value[m.url] = 'saved'
    if (brand.value === key && (triageStatus.value || triageTag.value)) await load()
  } catch (error) {
    triageStates.value[m.url] = 'error'
    if (brand.value !== key) return
    await load()
  } finally {
    triaging.value = triaging.value.filter(item => item !== pendingKey)
  }
}
const replyLabels = { saving: 'Сохраняем…', saved: 'Сохранено', error: 'Не сохранено' }
async function saveReplyText(url: string, reply: string, brandKey: string) {
  const result = await $fetch<{ reply: string; reply_at: string | null }>('/api/triage/reply', {
    method: 'PUT', query: { brand: brandKey }, body: { url, reply },
  })
  const mention = data.value?.mentions.find(item => item.url === url)
  if (mention) {
    mention.reply = result.reply
    mention.reply_at = result.reply_at
  }
}
const { states: replyStates, queue: queueReply, flush: flushReply } = useReplyDrafts(saveReplyText)
function replyLabel(url: string) {
  const state = replyStates.value[url]
  return state ? replyLabels[state] : ''
}
async function downloadReport(format: 'html' | 'json') {
  try {
    const result = await $fetch<{ filename: string; content: string }>('/api/reports', {
      query: { brand: brand.value, days: statsDays.value, format },
    })
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([result.content], { type: format === 'html' ? 'text/html;charset=utf-8' : 'application/json;charset=utf-8' }))
    link.download = result.filename
    link.click()
    URL.revokeObjectURL(link.href)
  } catch {
    actionError.value = 'Не удалось сформировать отчёт.'
  }
}
async function schedule(automatic: boolean) {
  const topic = current.value
  if (!topic || updating.value) return
  updating.value = true
  scheduleError.value = ''
  try {
    const updated = await $fetch<Topic>('/api/schedule', { method: 'PUT', query: { brand: topic.brand },
      body: { automatic, minutes: intervalMinutes.value } })
    ++refreshId
    topics.value = topics.value.map(t => t.brand === updated.brand ? updated : t)
    if (brand.value === updated.brand) intervalMinutes.value = updated.minutes
    markShown()
  } catch (e: any) {
    scheduleError.value = e?.data?.detail || `Не удалось сохранить расписание для проекта «${topic.name}». Проверьте соединение и интервал.`
  } finally { updating.value = false }
}
async function resumeTopic() {
  const topic = current.value
  if (!topic || updating.value) return
  updating.value = true
  collectError.value = ''
  try {
    const updated = await $fetch<Topic>('/api/topics', { method: 'PUT', query: { brand: topic.brand },
      body: { aliases: topic.aliases, exclusions: topic.exclusions, platforms: topic.platforms, minutes: topic.minutes, enabled: true } })
    topics.value = topics.value.map(t => t.brand === updated.brand ? updated : t)
    markShown()
  } catch (e: any) {
    collectError.value = e?.data?.detail || 'Не удалось возобновить проект. Повторите попытку.'
  } finally { updating.value = false }
}
async function collect() {
  submitting.value = true
  collectError.value = ''
  localStart.value = Math.floor(Date.now() / 1000)
  try {
    await $fetch('/api/runs', { method: 'POST', query: { brand: brand.value } })
    await refresh()
  } catch (e: any) {
    localStart.value = 0
    collectError.value = e?.data?.detail || 'Не удалось запустить сбор. Проверьте состояние проекта.'
  } finally { submitting.value = false }
}
async function create() {
  saving.value = true
  formError.value = ''
  const body = { aliases: split(form.value.aliases), exclusions: split(form.value.exclusions),
    platforms: form.value.platforms, minutes: form.value.minutes }
  try {
    if (editing.value) {
      await $fetch<Topic>('/api/topics', { method: 'PUT', query: { brand: brand.value },
        body: { ...body, enabled: form.value.enabled } })
      dialog.value?.close()
      await refresh()
    } else {
      const topic = await $fetch<Topic>('/api/topics', { method: 'POST', body: { name: form.value.name, ...body } })
      topics.value = [topic, ...topics.value.filter(t => t.brand !== topic.brand)]
      select(topic.brand)
      dialog.value?.close()
      topicDraft.clear()
      topicDraftRestored.value = false
      form.value = blank()
      await collect()
    }
  } catch (e: any) {
    const detail = e?.data?.detail
    formError.value = typeof detail === 'string' ? detail
      : e?.status === 422 ? 'Проверьте поля: нужна хотя бы одна площадка и интервал от 1 до 10080 минут.'
      : 'Не удалось сохранить проект. Проверьте соединение и повторите попытку.'
  } finally { saving.value = false }
}
function openNew() {
  editing.value = false
  formError.value = ''
  topicDraft.stop()
  form.value = blank()
  dialog.value?.showModal()
  topicDraftRestored.value = topicDraft.restore('signal.draft.topic.new')
}
function openEdit() {
  const topic = current.value
  if (!topic) return
  topicDraft.stop()
  topicDraftRestored.value = false
  editing.value = true
  formError.value = ''
  form.value = { name: topic.name, aliases: topic.aliases.join(', '), exclusions: topic.exclusions.join(', '),
    platforms: [...topic.platforms], minutes: topic.minutes, enabled: topic.enabled }
  dialog.value?.showModal()
  void nextTick(() => dialog.value?.querySelector<HTMLInputElement>('input:not(:disabled)')?.focus())
}
async function goPage(delta: number) {
  page.value += delta
  await load()
  await nextTick()
  const summary = document.querySelector<HTMLElement>('.summary')
  summary?.scrollIntoView({ block: 'start' })
  summary?.focus({ preventScroll: true })
}
let timer: ReturnType<typeof setTimeout>
watch(platform, () => { if (!restoring) source.value = '' })
watch([platform, source, search, domain, showHidden, sentiment, triageStatus, triageTag], () => {
  if (restoring) return
  page.value = 0
  clearTimeout(timer)
  timer = setTimeout(load, 220)
})
let poll: ReturnType<typeof setTimeout>
async function pollTopics() {
  if (!document.hidden && !updating.value && !saving.value) await refresh(false)
  if (mounted) poll = setTimeout(pollTopics, topics.value.some(t => t.running) ? 2000 : 10000)
}
let mounted = false
function resume() { if (!document.hidden) void refresh(false) }
onMounted(() => {
  mounted = true
  wideQuery = matchMedia('(min-width: 901px)')
  wide.value = wideQuery.matches
  wideQuery.addEventListener('change', onWide)
  void pollTopics()
  document.addEventListener('visibilitychange', resume)
  window.addEventListener('popstate', applyUrl)
})
onUnmounted(() => {
  mounted = false
  clearTimeout(poll)
  clearTimeout(timer)
  clearTimeout(undoTimer)
  clearInterval(clock)
  wideQuery?.removeEventListener('change', onWide)
  document.removeEventListener('visibilitychange', resume)
  window.removeEventListener('popstate', applyUrl)
})
</script>

<template>
  <a class="skip" href="#content">Перейти к содержимому</a>
  <div class="shell">
    <aside class="sidebar">
      <div class="brandrow"><strong class="logo"><Radio />Сигнал</strong><span class="tag">Мониторинг брендов</span></div>
      <div>
        <label class="project-label" for="project-select">Проект</label>
        <div class="switcher">
          <select id="project-select" v-model="brand" aria-label="Проект" @change="select(brand)">
            <option v-for="t in topics" :key="t.brand" :value="t.brand">{{ t.name }} · {{ t.total }}</option>
          </select>
          <button class="primary new-topic" aria-label="Новый проект" title="Новый проект" @click="openNew"><Plus /></button>
        </div>
      </div>
      <nav class="sections" aria-label="Разделы">
        <a :href="sectionHref('overview')" :aria-current="view==='overview' ? 'page' : undefined" @click.prevent="openSection('overview')"><Activity />Сводка</a>
        <span class="nav-group">Проект</span>
        <a :href="sectionHref('feed')" :aria-disabled="!current" :aria-current="view==='feed' ? 'page' : undefined" @click.prevent="openSection('feed')"><Inbox />Упоминания</a>
        <a :href="sectionHref('reviews')" :aria-disabled="!current" :aria-current="view==='reviews' ? 'page' : undefined" @click.prevent="openSection('reviews')"><MessageSquare />Отзывы</a>
        <a :href="sectionHref('analytics')" :aria-disabled="!current" :aria-current="view==='analytics' ? 'page' : undefined" @click.prevent="openSection('analytics')"><Activity />Аналитика</a>
        <a :href="sectionHref('compare')" :aria-disabled="!current" :aria-current="view==='compare' ? 'page' : undefined" @click.prevent="openSection('compare')"><BarChart3 />Сравнение</a>
        <a v-if="current?.platforms.includes('news')" :href="sectionHref('publishers')" :aria-current="view==='publishers' ? 'page' : undefined" @click.prevent="openSection('publishers')"><Radio />Источники</a>
        <a :href="sectionHref('history')" :aria-disabled="!current" :aria-current="view==='history' ? 'page' : undefined" @click.prevent="openSection('history')"><History />История</a>
        <span class="nav-group">Данные</span>
        <a :href="sectionHref('cards')" :aria-disabled="!current" :aria-current="view==='cards' ? 'page' : undefined" @click.prevent="openSection('cards')"><Building2 />Карточки</a>
        <a :href="sectionHref('alerts')" :aria-disabled="!current" :aria-current="view==='alerts' ? 'page' : undefined" @click.prevent="openSection('alerts')"><Bell />Оповещения</a>
        <a :href="sectionHref('connections')" :aria-current="view==='connections' ? 'page' : undefined" @click.prevent="openSection('connections')"><Plug />Подключения</a>
      </nav>
      <details v-if="current" class="states" :open="wide">
        <summary>Последняя проверка площадок</summary>
        <div class="state-list">
          <div v-for="p in current.platforms" :key="p" class="state">
            <b>{{ labels[p] }}</b><small>{{ last(p) ? `Начало: ${date(last(p)!.started)}` : '—' }}</small>
            <span :class="{bad:last(p)?.error}">{{ status(last(p)) }}</span>
          </div>
        </div>
      </details>
    </aside>
    <div class="maincol">
      <header class="topbar">
        <div><small v-if="current && !['overview','connections'].includes(view)">{{ current.name }}</small><h1>{{ topTitle }}</h1></div>
        <div class="bar top-actions">
          <label v-if="['overview','compare','analytics'].includes(view)" class="period top-period">Период<select v-model.number="statsDays" aria-label="Период"><option :value="7">7 дней</option><option :value="30">30 дней</option><option :value="90">90 дней</option></select></label>
          <button v-if="current && view==='feed'" class="outline" :disabled="exporting" aria-label="Экспорт ленты в CSV" title="Экспорт ленты в CSV" @click="exportCsv"><Download :class="{spin:exporting}" /><span class="hide-sm">CSV</span></button>
          <button class="outline" aria-label="Обновить данные" title="Обновить данные" @click="error=''; feedError=''; collectError=''; scheduleError=''; reloadWorkspace()"><RefreshCw :class="{spin:feedLoading}" /></button>
          <button v-if="current && !['overview','connections'].includes(view)" class="outline" aria-label="Настройки проекта" title="Настройки проекта" @click="openEdit"><Pencil /></button>
          <button v-if="current && !['overview','connections'].includes(view)" class="primary" :disabled="current.running || submitting || updating" @click="current.enabled ? collect() : resumeTopic()">
            <RefreshCw :class="{spin:collecting}" />{{ collecting ? 'Идёт сбор…' : !current.enabled ? 'Возобновить проект' : 'Запустить сбор' }}
          </button>
          <button v-if="current?.running" class="outline" :disabled="cancelling" @click="cancelRun"><Square />{{ cancelling ? 'Останавливаем…' : 'Остановить сбор' }}</button>
        </div>
      </header>
      <main id="content" class="contentwrap" tabindex="-1">
        <div v-if="error" class="alert"><span role="alert">{{ error }}</span> <button @click="error = ''; reloadWorkspace()">Обновить</button></div>
        <p v-if="!ready">Загружаем проекты…</p>
        <section v-else-if="!topics.length && !error" class="welcome">
          <div class="signal"><Radio /></div>
          <h1>Что будем отслеживать?</h1>
          <p>Укажите название бренда. Система найдёт публикации и соберёт их в одной ленте.</p>
          <button class="primary" @click="openNew"><Plus />Создать первый проект</button>
        </section>
        <Overview v-else-if="view==='overview'" :days="statsDays" :version="workspaceVersion" @open="select" />
        <Compare v-else-if="view==='compare' && current" :days="statsDays" :topics="topics" :brand="brand" :version="workspaceVersion" :selected="comparison" @selection="setComparison" @open="select" />
        <Connections v-else-if="view==='connections'" :version="workspaceVersion" />
        <section v-else-if="current" class="content">
        <p v-if="collectError" role="alert" class="bad">{{ collectError }}</p>
        <div v-if="collecting" class="progress">
          <RefreshCw class="spin" aria-hidden="true"/>
          <b role="status" aria-live="polite">{{ current.running ? 'Идёт сбор' : 'Запускаем сбор…' }}</b>
          <span v-if="elapsed" aria-hidden="true">{{ elapsed }}</span>
          <small v-if="runningPlatforms">Площадки: {{ runningPlatforms }}</small>
          <small class="end">Сбор идёт на сервере и продолжится, если закрыть вкладку.</small>
        </div>
        <details class="schedule-settings">
        <summary>Расписание · {{ scheduleStatus }}</summary>
        <form class="schedule bar" @submit.prevent="schedule(true)">
          <div class="schedule-info">
            <button type="button" role="switch" :aria-checked="current.automatic" :disabled="updating || (!current.enabled && !current.automatic)"
              @click="current.automatic ? schedule(false) : ($event.currentTarget as HTMLButtonElement).form?.requestSubmit()">
              <span class="toggle" aria-hidden="true"/>Автосбор
            </button>
            <small role="status" :class="{ bad: current.automatic && !current.scheduler_ok }">{{ scheduleStatus }}</small>
          </div>
          <label class="bar">Интервал, мин<input v-model.number="intervalMinutes" type="number" min="1" max="10080" required :disabled="updating || !current.enabled"></label>
          <button v-if="intervalMinutes !== current.minutes" class="primary" :disabled="updating || !current.enabled">Сохранить</button>
          <p v-if="scheduleError" role="alert" class="bad error-line">{{ scheduleError }}</p>
        </form>
        </details>
        <p v-if="stale" class="stale"><span role="status">Появились новые данные.</span> <button class="link" @click="reloadWorkspace">Обновить</button></p>
        <PublisherList v-if="view==='publishers'" :key="brand" :brand="brand" :version="catalogVersion" @open="showPublisher" />
        <Cards v-else-if="view==='cards'" :key="brand" :brand="brand" :version="workspaceVersion" />
<Reviews v-else-if="view==='reviews' && current" :key="brand" :brand="brand" :version="workspaceVersion" />
        <Alerts v-else-if="view==='alerts'" :key="brand" :brand="brand" :version="workspaceVersion" />
        <template v-else-if="view==='analytics'">
          <p v-if="statsLoading" role="status">Считаем аналитику…</p>
          <div v-if="statsError" class="bar bad"><span role="alert">{{ statsError }}</span><button class="link" @click="loadStats">Повторить</button></div>
          <template v-if="stats && stats.brand === brand">
            <div class="analytics-tools">
              <p class="analytics-context">{{ current.name }} · {{ stats.days }} дней по дате {{ dateFieldLabel }}{{ stats.include_hidden ? ', включая скрытые упоминания' : ', без скрытых упоминаний' }}.</p>
              <div class="bar report-actions">
                <button class="outline" @click="downloadReport('html')"><Download />Отчёт HTML</button>
                <button class="outline" @click="downloadReport('json')"><Download />Отчёт JSON</button>
              </div>
            </div>
            <div class="bar analytics-filters">
              <label class="period">Дата<select v-model="statsDateField" aria-label="Дата периода аналитики"><option value="found">обнаружения</option><option value="published">публикации</option></select></label>
              <label class="period">Скрытые<select v-model="statsIncludeHidden" aria-label="Учитывать скрытые упоминания"><option :value="true">учитывать</option><option :value="false">не учитывать</option></select></label>
              <small v-if="stats.undated" class="analytics-note">Без даты публикации: {{ formatNumber(stats.undated) }}.</small>
            </div>
            <p v-if="stalePlatforms.length" class="stale"><span role="status">Нет успешных проверок за неделю: {{ stalePlatforms.join(' · ') }}.</span></p>
            <h2 class="sr-only">Аналитика проекта</h2>
            <div class="cards">
              <button class="metric" @click="drillAnalytics()"><small>Обнаружено за {{ stats.days }} дней</small><b>{{ formatNumber(stats.total) }}</b><small class="metric-sub">{{ formatNumber(stats.stories) }} сюжетов</small></button>
              <button class="metric" @click="drillAnalytics({ hidden: true })"><small>Скрыто</small><b>{{ formatNumber(stats.hidden) }}</b><small class="metric-sub">показать</small></button>
              <div><small>Повторов по заголовку</small><b>{{ formatNumber(stats.repeats) }}</b></div>
              <div><small>С фрагментом текста</small><b>{{ Math.round(stats.excerpt_coverage * 100) }}%</b></div>
            </div>
            <p class="chart-caption">Сюжеты группируются по заголовку; записи без заголовка — по ссылке.</p>
            <h3>По дням</h3>
            <div class="day-chart" role="group" aria-label="Упоминания по дням">
              <template v-for="d in daily" :key="d.day">
                <button v-if="d.total" class="day" :title="`${d.day}: ${d.total}`" :aria-label="`${d.day}: ${d.total} упоминаний`" @click="drillAnalytics({ day: d.day })"><i :style="{height: Math.max(2, 100*d.total/dailyMax)+'%'}"/></button>
                <div v-else class="day" aria-hidden="true"></div>
              </template>
            </div>
            <p class="chart-caption">Максимум за день: {{ dailyMax }} · нажмите на день, чтобы открыть ленту; значения доступны ниже</p>
            <details class="chart-data">
              <summary>Значения по дням</summary>
              <ul><li v-for="d in daily" :key="d.day"><span>{{ d.day }}</span><b>{{ d.total }}</b></li></ul>
            </details>
            <p v-if="!stats.total" class="notice">За выбранный период упоминаний нет.</p>
            <h3>По площадкам</h3>
            <ul class="bars"><li v-for="(n,p) in stats.by_platform" :key="p"><button @click="drillAnalytics({ platform: p })">{{ labels[p as Platform] }}</button><i :style="{width: (100*n/Math.max(1,stats.total))+'%'}"/><b>{{ n }}</b></li></ul>
            <h3 id="analytics-sources">Источники · топ-20 за период</h3>
            <p id="table-scroll-hint" class="table-hint">Если таблица не помещается, прокрутите её по горизонтали. С клавиатуры — стрелками после перехода к таблице.</p>
            <div class="table-scroll" role="region" aria-labelledby="analytics-sources" aria-describedby="table-scroll-hint" tabindex="0">
            <table><caption>Упоминания по источникам за {{ stats.days }} дней по дате {{ dateFieldLabel }}{{ stats.include_hidden ? ', включая скрытые' : ', без скрытых' }}</caption><thead><tr><th scope="col">Источник</th><th scope="col">Площадка</th><th scope="col">Упоминаний</th><th scope="col">Скрыто</th><th scope="col">Последнее обнаружение</th></tr></thead><tbody>
              <tr v-for="s in stats.top_sources" :key="s.domain"><td><button class="link" @click="drillAnalytics({ domain: s.domain })">{{ s.name }}</button></td><td>{{ labels[s.platform] }}</td><td>{{ s.mentions }}</td><td>{{ s.hidden }}</td><td>{{ date(s.last_found.replace(' ', 'T') + 'Z') }}</td></tr>
            </tbody></table>
            </div>
            <h3 id="analytics-runs">Работа сбора · запуски</h3>
            <div class="table-scroll" role="region" aria-labelledby="analytics-runs" aria-describedby="table-scroll-hint" tabindex="0">
            <table><caption>Запуски, начатые за последние {{ stats.days }} дней</caption><thead><tr><th scope="col">Площадка</th><th scope="col">Запусков</th><th scope="col">Успешных</th><th scope="col">Незавершённых</th><th scope="col">Новых</th><th scope="col">Последнее завершение</th><th scope="col">Последний успех</th></tr></thead><tbody>
              <tr v-for="h in stats.health" :key="h.platform"><td>{{ labels[h.platform] }}</td><td>{{ h.attempts }}</td><td>{{ h.ok }}</td><td>{{ h.unfinished }}</td><td>{{ h.added }}</td><td>{{ h.last_finished ? date(h.last_finished) : '—' }}</td><td>{{ h.last_ok ? date(h.last_ok) : '—' }}</td></tr>
            </tbody></table>
            </div>
            <h3>Где найдено совпадение</h3>
            <p><small>Фрагмент текста сохранён у {{ Math.round(stats.excerpt_coverage * 100) }}% упоминаний. Точность поиска пока не измеряется — нужна разметка.</small></p>
            <ul class="bars match-locations"><li v-for="(n,kind) in stats.matched_in" :key="kind"><button @click="drillAnalytics({ matchedIn: String(kind) })">{{ matchLabels[kind as keyof typeof matchLabels] || 'Место совпадения не сохранено' }}</button><b>{{ n }}</b></li></ul>
          </template>
        </template>
        <p v-else-if="!data && !feedError" role="status">Загрузка…</p>
        <div v-else-if="!data" class="bar bad"><span role="alert">{{ feedError }}</span><button class="link" @click="load">Повторить</button></div>
        <template v-else-if="view==='history'">
          <p v-if="!data.runs.length">Проверок пока нет</p>
          <article v-for="(r,index) in data.runs" :key="index">
            <div class="meta"><Activity />{{ labels[r.platform] }}<time>Начало: {{ date(r.started) }}</time></div>
            <p :class="{bad:r.error}">{{ status(r) }}</p>
            <details v-if="r.error" class="error-details"><summary>Технические подробности</summary><pre>{{ r.error }}</pre></details>
          </article>
        </template>
        <template v-else>
          <div v-if="feedError" class="bar bad"><span role="alert">{{ feedError }}</span><button class="link" @click="load">Повторить</button></div>
          <div class="filters">
            <label><Search/><input v-model="search" type="search" maxlength="200" placeholder="Поиск по тексту" aria-label="Поиск по тексту"></label>
            <select v-model="platform" aria-label="Площадка" @change="domain='' "><option value="">Все площадки</option><option v-for="p in (current?.platforms || [])" :key="p" :value="p">{{ labels[p] }}</option></select>
            <button v-if="domain" class="outline domain" aria-label="Сбросить фильтр источника" @click="domain=''">{{ domain }} <X /></button>
            <select v-else v-model="source" aria-label="Источник"><option value="">Все источники</option><option v-for="s in data.sources" :key="s">{{ s }}</option></select>
            <select v-model="sentiment" aria-label="Тональность"><option value="">Любая тональность</option><option value="positive">Позитив</option><option value="neutral">Нейтрально</option><option value="negative">Негатив</option></select>
            <div class="seg" role="group" aria-label="Что показывать">
              <button :aria-pressed="!showHidden" @click="showHidden=false">Видимые</button>
              <button :aria-pressed="showHidden" @click="showHidden=true">Скрытые · {{ data.hidden_total }}</button>
            </div>
          </div>
          <div class="triage-filters">
            <select v-model="triageStatus" aria-label="Фильтр по статусу"><option value="">Все статусы</option><option value="new">Новое</option><option value="in_progress">В работе</option><option value="done">Готово</option><option value="ignored">Игнорировано</option></select>
            <input v-model.trim="triageTag" maxlength="60" placeholder="Фильтр по тегу" aria-label="Фильтр по тегу">
          </div>
          <div v-if="day || matchedIn" class="bar active-filters">
            <button v-if="day" class="outline" @click="day=''">День: {{ day }} · {{ dateFieldLabel }} <X /></button>
            <button v-if="matchedIn" class="outline" @click="matchedIn=''">{{ matchLabels[matchedIn as keyof typeof matchLabels] || 'Место совпадения не сохранено' }} <X /></button>
          </div>
          <details class="saved-section">
          <summary>Сохранённые виды</summary>
          <div class="bar saved-views">
            <label>Вид<select v-model="activeView" aria-label="Сохранённый вид" @change="applyView(activeView)"><option value="">Сохранённые виды</option><option v-for="saved in savedViews" :key="saved.name" :value="saved.name">{{ saved.name }}</option></select></label>
            <input v-model.trim="viewName" maxlength="60" placeholder="Название вида" aria-label="Название вида">
            <button class="outline" :disabled="!viewName" @click="saveView">Сохранить вид</button>
            <button class="outline" :disabled="!activeView" @click="deleteView">Удалить вид</button>
          </div>
          </details>
          <p v-if="showHidden" class="notice">Показаны только скрытые упоминания. «Вернуть» восстановит запись в ленте.
            <button class="link" @click="showHidden=false">Вернуться в ленту</button></p>
          <p v-if="actionError" role="alert" class="bad">{{ actionError }}</p>
          <div class="bar summary" tabindex="-1">
            <span aria-live="polite">{{ showHidden ? 'Скрытых по фильтрам' : 'В ленте по фильтрам' }}: {{ data.total }}</span>
            <small class="summary-note" :title="showHidden ? 'Показаны только скрытые упоминания' : 'Сначала новые. Показаны все сохранённые упоминания, включая старые публикации.'">{{ showHidden ? 'только скрытые' : 'сначала новые' }} · скрыто всего: {{ data.hidden_total }}</small>
            <button v-if="hasFilters || showHidden" class="end" @click="reset">Сбросить фильтры</button>
          </div>
          <p v-if="!data.total">{{ current.running ? 'Ищем публикации…' : showHidden ? 'По этим фильтрам скрытых нет.' : hasFilters ? 'По этим фильтрам ничего не найдено.' : 'Упоминаний пока нет. Посмотрите результаты проверок в истории.' }}<button v-if="hasFilters || showHidden" class="link" @click="reset">Сбросить фильтры</button></p>
          <article v-for="(m,index) in data.mentions" :key="m.url">
            <div class="meta"><b>{{ m.source }}</b><span v-if="labels[m.platform] !== m.source" :class="'p-'+m.platform">{{ labels[m.platform] }}</span><span v-if="m.sentiment" :class="'s-'+m.sentiment">{{ sentimentLabels[m.sentiment] }}</span><button class="end hide" :aria-label="(m.hidden ? 'Вернуть' : 'Скрыть') + ' упоминание «' + m.title + '»'" :disabled="hiding === m.url" @click="toggleHidden(m, index)">{{ m.hidden ? 'Вернуть' : 'Скрыть' }}</button></div>
            <div class="mention-dates"><time v-if="m.published" :datetime="m.published">Опубликовано: {{ date(m.published) }}</time><span v-else>Дата публикации неизвестна</span><time :datetime="m.found_at.replace(' ', 'T') + 'Z'">Обнаружено: {{ date(m.found_at.replace(' ', 'T') + 'Z') }}</time></div>
            <a :href="m.url" target="_blank" rel="noopener noreferrer">{{ m.title }}<ArrowUpRight /></a>
            <p v-if="m.excerpt && m.matched_in" class="excerpt"><strong>{{ matchLabels[m.matched_in] }}</strong> · {{ m.excerpt }}</p>
            <p v-if="m.aspects?.length" class="aspects"><small>Аспекты: {{ m.aspects.map(a => aspectLabels[a] || a).join(' · ') }}</small></p>
            <div class="bar triage">
              <select v-model="m.triage_status" :disabled="triaging.includes(`${brand}:${m.url}`)" aria-label="Статус упоминания" @change="saveTriage(m)"><option value="new">Новое</option><option value="in_progress">В работе</option><option value="done">Готово</option><option value="ignored">Игнорировано</option></select>
              <input :value="m.triage_tags.join(', ')" :disabled="triaging.includes(`${brand}:${m.url}`)" placeholder="Теги через запятую" aria-label="Теги упоминания" @change="m.triage_tags = split(($event.currentTarget as HTMLInputElement).value); saveTriage(m)">
              <input v-model="m.triage_note" :disabled="triaging.includes(`${brand}:${m.url}`)" maxlength="1000" placeholder="Заметка" aria-label="Заметка к упоминанию" @change="saveTriage(m)">
              <small v-if="triageStates[m.url]" class="end">{{ triageLabel(m.url) }}</small>
            </div>
            <div class="bar reply">
              <input v-model="m.reply" :disabled="triaging.includes(`${brand}:reply:${m.url}`)" maxlength="2000" placeholder="Черновик ответа" aria-label="Черновик ответа" @input="queueReply(m.url, m.reply, brand)">
              <button :disabled="triaging.includes(`${brand}:reply:${m.url}`)" @click="flushReply(m.url, m.reply, brand)">Сохранить ответ</button>
              <small v-if="replyStates[m.url]" class="end">{{ replyLabel(m.url) }}</small>
              <small v-else-if="m.reply_at" class="end">Сохранён {{ date(m.reply_at) }}</small>
            </div>
          </article>
          <div v-if="data.total > 30" class="bar pages">
            <button :disabled="!page" aria-label="Назад" @click="goPage(-1)"><ChevronLeft /></button>
            {{ page+1 }} из {{ Math.ceil(data.total/30) }}
            <button :disabled="(page+1)*30 >= data.total" aria-label="Далее" @click="goPage(1)"><ChevronRight /></button>
          </div>
        </template>
        </section>
      </main>
    </div>
  </div>
  <dialog ref="dialog" aria-labelledby="topic-title">
    <form @submit.prevent="create">
      <div class="bar"><h1 id="topic-title">{{ editing ? 'Настройки проекта' : 'Новый проект' }}</h1><button type="button" class="end" aria-label="Закрыть" @click="dialog?.close()"><X/></button></div>
      <label>Название бренда<input v-model.trim="form.name" :disabled="editing" autofocus required maxlength="120" placeholder="Например, Додо Пицца"></label>
      <small v-if="topicDraftRestored" class="hint">Восстановлен несохранённый черновик.</small>
      <small v-if="editing">Название бренда изменить нельзя.</small>
      <label>Другие названия<input v-model="form.aliases" placeholder="Через запятую"></label>
      <label>Исключить слова и фразы<input v-model="form.exclusions" placeholder="Например, вакансия, резюме"></label>
      <fieldset><legend>Площадки</legend><label v-for="(label,p) in labels" :key="p"><input v-model="form.platforms" type="checkbox" :value="p">{{ label }}</label></fieldset>
      <small>СМИ — поиск по названию бренда. VK, Telegram и YouTube — открытые страницы с ограничениями или отдельно настроенный API. Дзен — архив; Яндекс.Карты и 2ГИС — публичные отзывы (2ГИС требует ключ); Avito — публичные объявления только при явном разрешении. Полнота сбора зависит от доступности источников.</small>
      <label>Интервал планировщика, мин<input v-model.number="form.minutes" required type="number" min="1" max="10080"></label>
      <label v-if="editing" class="check"><input v-model="form.enabled" type="checkbox">Собирать проект (без галочки проект на паузе)</label>
      <small v-else>Первый сбор начнётся сразу. Автосбор можно включить в проекте.</small>
      <div v-if="formError" role="alert" class="bad">{{ formError }}</div>
      <button class="primary submit" :disabled="saving || !form.name || !form.platforms.length">{{ saving ? 'Сохраняем…' : editing ? 'Сохранить настройки' : 'Создать и запустить' }}</button>
    </form>
  </dialog>
  <div v-if="undo" class="toast" @mouseenter="pauseUndo" @mouseleave="resumeUndo" @focusin="pauseUndo" @focusout="resumeUndo">
    <span role="status">Упоминание скрыто</span>
    <button class="link" @click="undoHide">Вернуть</button>
    <button class="outline" aria-label="Закрыть сообщение" @click="undo = null"><X /></button>
  </div>
</template>
