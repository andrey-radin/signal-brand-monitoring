<script setup lang="ts">
import { Search, ArrowUpRight } from '@lucide/vue'

const outcomes = {
  scanned: 'С публикациями', empty: 'Нет публикаций', missing: 'Лента не найдена',
  error: 'С ошибками', waiting: 'Без проверок', paused: 'На паузе',
}
type Publisher = {
  coverage: keyof typeof outcomes
  domain: string; name: string; paused: boolean; mentions: number; manual: boolean
  checked: number | null; scanned: number | null; error: string | null
  method: 'rss' | 'sitemap' | 'discovery' | null
}
const props = defineProps<{ brand: string; version: number }>()
defineEmits<{ open: [domain: string] }>()
const rows = ref<Publisher[]>([])
const coverage = computed(() => (Object.keys(outcomes) as (keyof typeof outcomes)[]).map(key => ({
  key, label: outcomes[key], count: rows.value.filter(row => row.coverage === key).length,
})))
const query = ref('')
const filter = ref('all')
const order = ref('mentions')
const pending = ref('')
const loaded = ref(false)
const readError = ref(false)
const message = ref('')
const adding = ref(false)
const address = ref('')
const problem = ref('')
const methods = { rss: 'RSS / Atom', sitemap: 'Карта сайта', discovery: 'Поиск ленты' }
const date = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const visible = computed(() => {
  const text = query.value.trim().toLowerCase()
  const result = rows.value.filter(row => {
    if (!`${row.name} ${row.domain}`.toLowerCase().includes(text)) return false
    switch (filter.value) {
      case 'manual': return row.manual
      case 'matches': return row.mentions > 0
      default: return filter.value === 'all' || row.coverage === filter.value
    }
  })
  if (order.value === 'name') result.sort((a,b) => a.name.localeCompare(b.name, 'ru'))
  if (order.value === 'checked') result.sort((a,b) => (b.checked ?? 0) - (a.checked ?? 0))
  return result
})
let request = 0
async function load() {
  if (pending.value) return
  const id = ++request
  try {
    const response = await $fetch<Publisher[]>('/api/publishers', { query: { brand: props.brand } })
    if (id !== request) return
    rows.value = response
    loaded.value = true
    readError.value = false
  } catch {
    if (id === request) readError.value = true
  }
}
async function addPublisher() {
  if (pending.value || !address.value.trim()) return
  ++request
  pending.value = 'adding'
  problem.value = message.value = ''
  try {
    const item = await $fetch<Publisher>('/api/publishers', {
      method: 'POST', query: { brand: props.brand }, body: { address: address.value.trim() },
    })
    rows.value = [item, ...rows.value.filter(row => row.domain !== item.domain)]
    adding.value = false
    query.value = address.value = ''
    order.value = 'mentions'
    filter.value = 'manual'
    message.value = `${item.domain} добавлен в проект «${props.brand}». ${item.paused ? 'Сбор на паузе.' : 'Публикации проверим при сборе проекта.'}`
  } catch (error) {
    const detail = (error as { data?: { detail?: unknown } }).data?.detail
    problem.value = typeof detail === 'string' ? detail : 'Не удалось добавить источник. Проверьте адрес и повторите попытку.'
  } finally { pending.value = '' }
}
async function toggle(row: Publisher) {
  if (pending.value) return
  ++request
  pending.value = row.domain
  message.value = ''
  try {
    const result = await $fetch<Publisher>('/api/publishers', {
      method: 'PUT', query: { brand: props.brand, domain: row.domain }, body: { paused: !row.paused },
    })
    Object.assign(row, result)
    message.value = `${row.name} — ${result.paused ? 'сбор приостановлен' : 'сбор возобновлён'}`
  } catch {
    message.value = `Не удалось изменить настройки ${row.name}. Повторите попытку.`
  } finally { pending.value = '' }
}
watch(() => props.version, load, { immediate: true })
</script>

<template>
  <section aria-label="Источники СМИ">
    <div class="bar intro">
      <h2>Источники СМИ</h2>
      <button :class="adding ? 'outline' : 'primary'" :disabled="!loaded || !!pending" :aria-expanded="adding" aria-controls="add-publisher" @click="adding=!adding; problem=''; message=''">
        {{ adding ? 'Отмена' : 'Добавить источник' }}
      </button>
    </div>
    <form v-if="adding" id="add-publisher" @submit.prevent="addPublisher">
      <label>Сайт или ссылка на RSS / Atom для проекта «{{ brand }}»
        <input v-model="address" required maxlength="2048" inputmode="url" autocapitalize="off" spellcheck="false" placeholder="example.ru или https://example.ru/rss" :disabled="!!pending" @input="problem=''">
      </label>
      <small>По домену поищем ленту, затем карту сайта. Для прямой ссылки проверим только указанную ленту.</small>
      <button class="primary" :disabled="!!pending || !address.trim()">{{ pending === 'adding' ? 'Проверяем…' : 'Проверить и добавить' }}</button>
      <span v-if="problem" role="alert" class="bad">{{ problem }}</span>
    </form>
    <div v-if="loaded" class="coverage" role="group" aria-label="Последняя прямая проверка по каждому изданию">
      <button v-for="entry in coverage" :key="entry.key" :aria-pressed="filter === entry.key"
        @click="filter = filter === entry.key ? 'all' : entry.key; query = ''">
        <b>{{ entry.count }}</b>{{ entry.label }}
      </button>
    </div>
    <div class="filters">
      <label><Search/><input v-model="query" type="search" aria-label="Найти издание" placeholder="Название или домен"></label>
      <select v-model="filter" aria-label="Фильтр источников">
        <option value="all">Все СМИ</option><option value="manual">Добавлены вручную</option><option value="matches">С упоминаниями</option><option v-for="entry in coverage" :key="entry.key" :value="entry.key">{{ entry.label }} ({{ entry.count }})</option>
      </select>
      <select v-model="order" aria-label="Сортировка источников">
        <option value="mentions">Больше упоминаний</option><option value="checked">Недавно проверены</option><option value="name">По названию</option>
      </select>
    </div>
    <div v-if="readError" class="bar bad"><span role="alert">Не удалось обновить источники.</span><button class="link" @click="load">Повторить</button></div>
    <p v-else-if="!loaded" role="status">Загружаем источники…</p>
    <template v-if="loaded">
      <div class="bar summary"><span role="status">Показано {{ visible.length }} из {{ rows.length }}</span><button v-if="filter !== 'all' || query" @click="filter='all'; query=''">Сбросить фильтры</button></div>
      <small>Сводка по всему проекту за последнюю прямую проверку каждого СМИ. «С публикациями» означает, что проверена хотя бы одна запись. Упоминания — за всё время.</small>
      <p v-if="message" role="status">{{ message }}</p>
      <p v-if="!visible.length">Подходящих источников нет.</p>
      <div v-else class="grid titles"><span>Издание</span><span>Прямая проверка</span><span>Проверено</span><span>Упоминания</span><span>Сбор</span></div>
      <article v-for="row in visible" :key="row.domain" class="grid">
        <div><strong>{{ row.name }}</strong><small v-if="row.name!==row.domain">{{ row.domain }}</small><small v-if="row.manual">Добавлен вручную</small></div>
        <div>
          <span :class="{ bad: row.error, good: row.coverage === 'scanned' }">{{ row.error ? 'Ошибка' : row.method === 'discovery' ? outcomes.missing : row.method ? methods[row.method] : 'Нет данных' }}</span>
          <small v-if="row.checked">{{ date.format(row.checked * 1000) }}</small>
        </div>
        <div><small class="mobile">Проверено</small>{{ row.scanned ?? '—' }}</div>
        <div><small class="mobile">Упоминания</small><button v-if="row.mentions" class="link" :aria-label="`Упоминания ${row.domain} — ${row.mentions}`" @click="$emit('open', row.domain)">{{ row.mentions }} <ArrowUpRight/></button><span v-else>0</span></div>
        <button class="control" role="switch" :aria-label="`Сбор с ${row.domain}`" :aria-checked="!row.paused" :disabled="!!pending" @click="toggle(row)">
          <span class="toggle" aria-hidden="true"/>{{ row.paused ? 'Пауза' : 'Вкл.' }}
        </button>
        <details v-if="row.error" class="issue bad"><summary>Технические подробности ошибки</summary>{{ row.method && methods[row.method] }} · {{ row.error }}</details>
      </article>
    </template>
  </section>
</template>

<style scoped>
section { container-type:inline-size }
.coverage { display:grid; grid-template-columns:repeat(6,minmax(0,1fr)); gap:4px; margin-bottom:16px; border-block:1px solid var(--line); padding-block:6px }
.coverage button { display:block; text-align:left; color:var(--muted); font-size:12px; padding:8px; overflow-wrap:anywhere }
.coverage b { display:block; font-size:21px; color:var(--ink); font-variant-numeric:tabular-nums }
.coverage button[aria-pressed=true] { background:var(--soft); box-shadow:inset 0 0 0 1px var(--accent); color:var(--accent) }
@container(max-width:760px) { .coverage { grid-template-columns:repeat(3,minmax(0,1fr)) } }
@container(max-width:400px) { .coverage { grid-template-columns:repeat(2,minmax(0,1fr)) } }
.intro { justify-content:space-between; flex-wrap:wrap; margin-bottom:16px }
.intro h2 { font-size:18px; color:var(--ink); text-transform:none; letter-spacing:-.02em; margin:0 }
form { margin-bottom:20px; gap:10px; grid-template-columns:minmax(0,1fr) }
form label,form input { min-width:0 }
form button { justify-self:start }
.grid { display:grid; grid-template-columns:minmax(0,1.6fr) minmax(0,1.2fr) 85px 100px 98px; gap:8px; align-items:center; font-size:14px; font-variant-numeric:tabular-nums; padding:14px 0 }
.titles { color:var(--muted); font-size:12px; margin-top:8px }
small { display:block; font-size:12px }
.mobile { display:none }
.link,.control { padding:6px 0; justify-content:start; min-height:36px }
.link,.good { color:var(--accent); font-weight:750 }
.issue { grid-column:1/-1; font-size:12px }
.issue summary { cursor:pointer; min-height:32px; display:flex; align-items:center }
@container(max-width:620px) {
  .titles { position:absolute; width:1px; height:1px; padding:0; margin:-1px; overflow:hidden; clip:rect(0 0 0 0); white-space:nowrap; border:0 }
  .grid:not(.titles) { grid-template-columns:minmax(0,1fr) minmax(0,1fr) 88px; margin-top:10px }
  .grid>div:first-child { grid-column:1/3 }
  .grid>div:nth-child(2) { grid-column:1/-1; display:flex; gap:8px; align-items:center; flex-wrap:wrap }
  .control { grid-column:3; grid-row:1 }
  .grid>div:nth-child(4) { grid-column:2/-1 }
  .mobile { display:block }
  .link { display:inline-flex; padding:0; min-height:24px }
}
</style>
