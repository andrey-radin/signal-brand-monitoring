<script setup lang="ts">
import { AlertTriangle, ArrowUpRight } from '@lucide/vue'

type Row = {
  brand: string; name: string; enabled: boolean; total: number; new: number; negative: number
  errors: number; unfinished: number; last_started: number | null; attention: number
}
type OverviewData = { days: number; topics: number; total: number; new: number; negative: number; errors: number; unfinished: number; rows: Row[] }

const props = defineProps<{ days: number; version?: number }>()
defineEmits<{ open: [brand: string] }>()
const data = ref<OverviewData>()
const loading = ref(true)
const failed = ref(false)
const search = ref('')
const filter = ref('all')
let request = 0
const rows = computed(() => {
  const query = search.value.trim().toLocaleLowerCase('ru-RU')
  return (data.value?.rows || []).filter(row =>
    (!query || `${row.name} ${row.brand}`.toLocaleLowerCase('ru-RU').includes(query)) &&
    (filter.value === 'all' || (filter.value === 'attention' && row.attention > 0) ||
      (filter.value === 'errors' && row.errors + row.unfinished > 0) ||
      (filter.value === 'negative' && row.negative > 0) ||
      (filter.value === 'paused' && !row.enabled)))
})
const attentionCount = computed(() => data.value?.rows.filter(row => row.attention > 0).length || 0)
const number = (value: number) => value.toLocaleString('ru-RU')

async function load() {
  const current = ++request
  loading.value = true
  failed.value = false
  try {
    const result = await $fetch<OverviewData>('/api/overview', { query: { days: props.days } })
    if (current === request) data.value = result
  } catch {
    if (current === request) failed.value = true
  } finally {
    if (current === request) loading.value = false
  }
}
watch([() => props.days, () => props.version], load, { immediate: true })
onBeforeUnmount(() => { request++ })
const date = (value: number | null) => value
  ? new Date(value * 1000).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
  : '—'
</script>

<template>
  <section aria-label="Сводка по всем проектам">
    <p v-if="loading" role="status">Считаем сводку…</p>
    <div v-else-if="failed" class="bar bad"><span role="alert">Не удалось загрузить сводку.</span><button class="link" @click="load">Повторить</button></div>
    <template v-else-if="data">
      <p class="context">Все проекты · последние {{ data.days }} дней по дате обнаружения. Сначала — ошибки и незавершённые проверки, затем негатив и новые упоминания.</p>
      <div class="cards">
        <div><small>Всего проектов</small><b>{{ number(data.topics) }}</b></div>
        <div><small>Упоминаний за период</small><b>{{ number(data.total) }}</b></div>
        <div><small>Новых за сутки</small><b>{{ number(data.new) }}</b></div>
        <div><small>Негативных за период</small><b>{{ number(data.negative) }}</b></div>
        <div><small>Проверок с ошибками</small><b>{{ number(data.errors) }}</b></div>
        <div><small>Не завершено проверок</small><b>{{ number(data.unfinished) }}</b></div>
      </div>
      <div class="list-heading"><h2 id="overview-attention">Проекты</h2><span>{{ attentionCount }} с сигналами внимания</span></div>
      <div class="list-tools">
        <label class="project-search">Найти проект<input v-model="search" type="search" placeholder="Название или ключ проекта" /></label>
        <label>Показать<select v-model="filter"><option value="all">Все проекты</option><option value="attention">С сигналами внимания</option><option value="errors">Ошибки и незавершённые</option><option value="negative">С негативом</option><option value="paused">На паузе</option></select></label>
      </div>
      <p class="list-count" role="status">Показано {{ rows.length }} из {{ data.topics }} · итоги выше — по всем проектам. Сигналы внимания: ошибки, незавершённые проверки, негатив или новые упоминания.</p>
      <p v-if="!data.rows.length" class="notice">Проектов пока нет.</p>
      <p v-else-if="!rows.length" class="notice">По этому запросу проектов нет. <button class="link" @click="search = ''; filter = 'all'">Сбросить фильтры</button></p>
      <div v-else class="table-scroll" role="region" aria-labelledby="overview-attention" tabindex="0">
        <table>
          <caption>Проекты за последние {{ data.days }} дней, отсортированы по числу ошибок, негатива и новых упоминаний</caption>
          <thead><tr><th scope="col">Проект</th><th scope="col">Упоминаний</th><th scope="col">Новых</th><th scope="col">Негативных</th><th scope="col">Ошибок</th><th scope="col">Не завершено</th><th scope="col">Последняя проверка</th><th scope="col"><span class="sr-only">Действие</span></th></tr></thead>
          <tbody>
            <tr v-for="row in rows" :key="row.brand">
              <td class="project-name"><button class="project-link" @click="$emit('open', row.brand)">{{ row.name }}</button><small>{{ row.brand }}<template v-if="!row.enabled"> · на паузе</template></small></td>
              <td>{{ number(row.total) }}</td><td>{{ number(row.new) }}</td><td>{{ number(row.negative) }}</td>
              <td><span v-if="row.errors" class="bad-cell"><AlertTriangle />{{ row.errors }}</span><span v-else>0</span></td>
              <td>{{ row.unfinished }}</td><td>{{ date(row.last_started) }}</td>
              <td><button class="link open" :aria-label="'Открыть проект ' + row.name" @click="$emit('open', row.brand)">Открыть <ArrowUpRight /></button></td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </section>
</template>

<style scoped>
.context { font-size:13px; color:var(--muted); margin:0 0 4px }
h2 { font-size:15px; color:var(--ink); text-transform:none; letter-spacing:-.01em; margin:18px 0 8px }
.bad-cell { color:#ad3522; font-weight:750; display:inline-flex; align-items:center; gap:4px }
.bad-cell svg { width:14px; height:14px }
.open { display:inline-flex; align-items:center; gap:4px; white-space:nowrap; min-height:32px }
td small { color:var(--muted) }
section { min-width:0 }
.cards { grid-template-columns:repeat(auto-fit,minmax(145px,1fr)) }
.list-heading { display:flex; align-items:baseline; justify-content:space-between; gap:12px; flex-wrap:wrap }
.list-heading span,.list-count { color:var(--muted); font-size:12px }
.list-count { margin:8px 0 12px }
.list-tools { display:flex; flex-wrap:wrap; gap:12px }
.list-tools label { display:grid; gap:5px; font-size:12px; font-weight:650; min-width:0 }
.project-search { flex:1 1 260px }
.list-tools input,.list-tools select { box-sizing:border-box; width:100%; min-width:0; min-height:38px; border:1px solid var(--line,#d7dfe0); border-radius:7px; padding:7px 10px; color:var(--ink); background:var(--surface,#fff); font:inherit }
.table-scroll { max-width:100%; max-height:65vh; overflow:auto }
table { width:100%; font-variant-numeric:tabular-nums }
th { position:sticky; top:0; z-index:1; background:var(--surface,#fff) }
th,td { padding:9px 12px }
th:nth-child(n+2):nth-child(-n+6),td:nth-child(n+2):nth-child(-n+6) { text-align:right }
.project-name { min-width:180px; max-width:280px; white-space:normal; overflow-wrap:anywhere }
.project-name small { display:block; margin-top:3px; font-size:11px }
.project-link { border:0; background:transparent; color:var(--ink); font:inherit; font-weight:750; text-align:left; padding:3px 0; cursor:pointer; overflow-wrap:anywhere }
.project-link:hover { text-decoration:underline }
:is(button,input,select):focus-visible { outline:2px solid var(--accent,#1d7a4f); outline-offset:3px }
@media(max-width:600px) { .list-tools label { flex:1 1 100% } .cards { grid-template-columns:repeat(2,minmax(0,1fr)) } }
</style>
