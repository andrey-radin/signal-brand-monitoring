<script setup lang="ts">
import { ArrowUpRight } from '@lucide/vue'

type TopicRow = {
  brand: string; name: string; total: number; share: number
  by_platform: Record<string, number>
  sentiment: { positive: number; neutral: number; negative: number }
}
type CompareData = { days: number; total: number; topics: TopicRow[] }
type TopicRef = { brand: string; name: string }

const props = defineProps<{ days: number; topics: TopicRef[]; brand: string; version?: number; selected?: string[] }>()
const emit = defineEmits<{ open: [brand: string]; selection: [brands: string[]] }>()
const labels = { news: 'СМИ', youtube: 'YouTube', vk: 'ВКонтакте', telegram: 'Telegram', dzen: 'Дзен', yandex: 'Яндекс.Карты', '2gis': '2ГИС', avito: 'Avito', rutube: 'Rutube', ok: 'Одноклассники', pikabu: 'Пикабу', tenchat: 'TenChat', habr: 'Хабр', otzovik: 'Отзовик', irecommend: 'IRecommend', yell: 'Yell', google_maps: 'Google Maps' } as Record<string, string>
const colors = ['#1d7a4f', '#2563eb', '#dc2626', '#db2777', '#0284c7', '#16a34a', '#9333ea', '#ea580c']
const data = ref<CompareData>()
const loading = ref(true)
const failed = ref(false)
const limit = 6
const selected = ref<string[]>([])
const draft = ref<string[]>([])
const search = ref('')
let request = 0
let initialized = false
const topicKeys = computed(() => JSON.stringify(props.topics.map(topic => topic.brand).sort()))
const suppliedSelectionKey = computed(() => JSON.stringify(props.selected))
const selectionKey = computed(() => JSON.stringify(selected.value))
const choices = computed(() => {
  const query = search.value.trim().toLocaleLowerCase('ru-RU')
  return props.topics.filter(topic => !query || `${topic.name} ${topic.brand}`.toLocaleLowerCase('ru-RU').includes(query))
})
const pending = computed(() => JSON.stringify(draft.value) !== JSON.stringify(selected.value))
const selectedNames = computed(() => selected.value.map(brand => props.topics.find(topic => topic.brand === brand)?.name || brand))

// Watch values, not polling array identities. An explicit [] must stay empty.
watch([topicKeys, suppliedSelectionKey], (_, previous) => {
  const available = new Set(props.topics.map(topic => topic.brand))
  const normalize = (brands: string[]) => [...new Set(brands)].filter(brand => available.has(brand)).slice(0, limit)
  if (props.selected !== undefined) {
    const next = normalize(props.selected)
    if (JSON.stringify(next) !== selectionKey.value || suppliedSelectionKey.value !== previous?.[1]) {
      selected.value = next
      draft.value = [...next]
    } else {
      draft.value = normalize(draft.value)
    }
    initialized = true
  } else if (!initialized || previous?.[1] !== undefined) {
    // Topics may arrive after mount; initialize defaults once they are available.
    if (!props.topics.length) return
    selected.value = normalize([props.brand, ...props.topics.map(topic => topic.brand)]).slice(0, 4)
    draft.value = [...selected.value]
    initialized = true
    emit('selection', [...selected.value])
  } else {
    selected.value = normalize(selected.value)
    draft.value = normalize(draft.value)
  }
}, { immediate: true })

function applySelection() {
  const available = new Set(props.topics.map(topic => topic.brand))
  selected.value = [...new Set(draft.value)].filter(brand => available.has(brand)).slice(0, limit)
  draft.value = [...selected.value]
  emit('selection', [...selected.value])
}

async function load() {
  const current = ++request
  if (!selected.value.length) {
    data.value = undefined
    loading.value = false
    failed.value = false
    return
  }
  loading.value = true
  failed.value = false
  try {
    const params = new URLSearchParams()
    for (const brand of selected.value) params.append('topics', brand)
    params.set('days', String(props.days))
    const result = await $fetch<CompareData>('/api/compare?' + params.toString())
    if (current === request) data.value = result
  } catch {
    if (current === request) failed.value = true
  } finally {
    if (current === request) loading.value = false
  }
}
watch([() => props.days, selectionKey, () => props.version], load, { immediate: true })
onBeforeUnmount(() => { request++ })
const platforms = (row: TopicRow) => Object.entries(row.by_platform).map(([key, value]) => `${labels[key] || key}: ${value}`).join(' · ')
</script>

<template>
  <section aria-label="Сравнение проектов">
    <div class="comparison-heading"><h2>Группа сравнения</h2><span>{{ selected.length }} из {{ topics.length }} проектов</span></div>
    <p class="context">Доля упоминаний рассчитывается только внутри выбранной группы. Начальная группа: текущий проект и до трёх других. Подберите проекты, которые имеет смысл сравнивать.</p>
    <details class="selection">
      <summary>Изменить группу · выбрано {{ draft.length }} из {{ limit }}</summary>
      <label class="search-label">Найти проект<input v-model="search" type="search" placeholder="Название или ключ проекта" /></label>
      <fieldset>
        <legend>Выберите до {{ limit }} проектов</legend>
        <div class="choices">
          <label v-for="topic in choices" :key="topic.brand" :class="{ chosen: draft.includes(topic.brand) }">
            <input v-model="draft" type="checkbox" :value="topic.brand" :disabled="draft.length >= limit && !draft.includes(topic.brand)" />
            <span>{{ topic.name }}<small>{{ topic.brand }}<template v-if="topic.brand === brand"> · текущий проект</template></small></span>
          </label>
          <p v-if="!choices.length" class="context">По этому запросу проектов нет.</p>
        </div>
      </fieldset>
      <div class="selection-actions"><button class="btn" :disabled="!pending" @click="applySelection">Применить группу</button><button class="link" :disabled="!draft.length" @click="draft = []">Снять выбор</button><span v-if="pending" role="status">Выбор изменён — примените группу.</span></div>
    </details>
    <p class="group-summary">В расчёте: {{ selectedNames.join(' · ') || 'проекты не выбраны' }}</p>
    <p v-if="loading" role="status">Сравниваем проекты…</p>
    <div v-else-if="failed" class="bar bad"><span role="alert">Не удалось сравнить проекты.</span><button class="link" @click="load">Повторить</button></div>
    <p v-else-if="!selected.length" class="notice">Выберите проекты и примените группу, чтобы сравнить упоминания.</p>
    <template v-else-if="data">
      <p class="context">За последние {{ data.days }} дней по дате обнаружения · {{ data.total.toLocaleString('ru-RU') }} упоминаний в {{ data.topics.length }} выбранных проектах.</p>
      <p v-if="!data.total" class="notice">За выбранный период упоминаний нет.</p>
      <template v-else>
        <h2 id="compare-share">Доля упоминаний в группе</h2>
        <div class="sharebar" role="img" :aria-label="'Доля голоса: ' + data.topics.map(t => `${t.name} ${Math.round(t.share * 100)}%`).join(', ')">
          <i v-for="(row, index) in data.topics" :key="row.brand" :style="{ width: (row.share * 100) + '%', background: colors[index % colors.length] }" :title="`${row.name}: ${Math.round(row.share * 100)}%`" />
        </div>
        <ul class="legend">
          <li v-for="(row, index) in data.topics" :key="row.brand"><i :style="{ background: colors[index % colors.length] }" />{{ row.name }} {{ Math.round(row.share * 100) }}%</li>
        </ul>
        <div class="table-scroll" role="region" aria-labelledby="compare-share" tabindex="0">
          <table>
            <caption>Сравнение проектов за {{ data.days }} дней по дате обнаружения</caption>
            <thead><tr><th scope="col">Проект</th><th scope="col">Доля</th><th scope="col">Упоминаний</th><th scope="col">Площадки</th><th scope="col">Тональность</th><th scope="col"><span class="sr-only">Действие</span></th></tr></thead>
            <tbody>
              <tr v-for="row in data.topics" :key="row.brand" :class="{ mine: row.brand === brand }">
                <td><b>{{ row.name }}</b> <span v-if="row.brand === brand" class="you">Текущий</span></td>
                <td>{{ Math.round(row.share * 100) }}%</td><td>{{ formatNumber(row.total) }}</td>
                <td>{{ platforms(row) || '—' }}</td>
                <td><span class="s-positive">Позитив {{ formatNumber(row.sentiment.positive) }}</span> · <span class="s-neutral">Нейтр. {{ formatNumber(row.sentiment.neutral) }}</span> · <span class="s-negative">Негатив {{ formatNumber(row.sentiment.negative) }}</span></td>
                <td><button class="link open" :aria-label="'Открыть проект ' + row.name" @click="$emit('open', row.brand)">Открыть <ArrowUpRight /></button></td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </template>
  </section>
</template>

<style scoped>
.context { font-size:13px; color:var(--muted); margin:0 0 4px }
h2 { font-size:15px; color:var(--ink); text-transform:none; letter-spacing:-.01em; margin:18px 0 8px }
.sharebar { display:flex; height:14px; border-radius:7px; overflow:hidden; background:#eef2f2 }
.sharebar i { display:block; height:100% }
.legend { list-style:none; display:flex; flex-wrap:wrap; gap:6px 16px; padding:0; margin:8px 0 4px; font-size:12px; color:var(--muted) }
.legend li { display:flex; align-items:center; gap:6px }
.legend i { width:9px; height:9px; border-radius:50% }
tr.mine td { background:#f2f8f5 }
.you { font-size:11px; color:var(--accent); border:1px solid var(--accent); border-radius:5px; padding:1px 5px }
.open { display:inline-flex; align-items:center; gap:4px; white-space:nowrap; min-height:32px }
td .s-positive { color:#1d6b3a } td .s-neutral { color:#4a5b60 } td .s-negative { color:#8f2f22 }
section { min-width:0 }
.comparison-heading { display:flex; flex-wrap:wrap; gap:8px 16px; align-items:baseline; justify-content:space-between }
.comparison-heading h2 { margin-top:0 }
.comparison-heading>span,.group-summary { font-size:12px; color:var(--muted); overflow-wrap:anywhere }
.selection { margin:14px 0; padding:12px; border:1px solid var(--line,#d7dfe0); border-radius:8px }
.selection summary { cursor:pointer; font-size:13px; font-weight:700; min-height:28px }
.search-label { display:grid; gap:5px; margin:12px 0; font-size:12px; font-weight:650 }
.search-label input { box-sizing:border-box; width:100%; min-width:0; min-height:38px; border:1px solid var(--line,#d7dfe0); border-radius:6px; padding:7px 10px; color:var(--ink); background:var(--surface,#fff); font:inherit }
fieldset { padding:0; border:0; margin:0; min-width:0 }
legend { font-size:12px; color:var(--muted); margin-bottom:8px }
.choices { display:grid; grid-template-columns:repeat(auto-fit,minmax(210px,1fr)); max-height:260px; overflow:auto; gap:4px; padding:3px }
.choices label { display:flex; align-items:center; gap:9px; padding:8px; border-radius:5px; font-size:13px; cursor:pointer; min-width:0 }
.choices label.chosen { background:var(--accent-soft,#edf5f0) }
.choices label span { overflow-wrap:anywhere; min-width:0 }
.choices input { flex:none; width:16px; height:16px; accent-color:var(--accent,#1d7a4f) }
.choices small { display:block; color:var(--muted); font-size:11px; margin-top:2px }
.selection-actions { display:flex; align-items:center; flex-wrap:wrap; gap:12px; margin-top:12px; font-size:12px; color:var(--muted) }
.selection-actions button { min-height:36px }
.table-scroll { max-width:100%; overflow:auto }
table { width:100%; font-variant-numeric:tabular-nums }
th:nth-child(2),th:nth-child(3),td:nth-child(2),td:nth-child(3) { text-align:right }
td:first-child { min-width:160px; max-width:240px; white-space:normal; overflow-wrap:anywhere }
td:nth-child(4),td:nth-child(5) { min-width:180px; max-width:300px; white-space:normal }
:is(button,input,summary):focus-visible { outline:2px solid var(--accent,#1d7a4f); outline-offset:3px }
@media(max-width:600px) { .choices { grid-template-columns:minmax(0,1fr) } .selection { padding:10px } }
</style>
