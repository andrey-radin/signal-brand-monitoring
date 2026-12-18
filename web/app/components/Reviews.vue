<script setup lang="ts">
type Review = {
  url: string; title: string; source: string; platform: string
  published: string | null; found_at: string; author: string
  rating: number | null; body: string; provenance: Record<string, unknown>
  reply: string; reply_at: string | null
  triage_status: string; triage_tags: string[]; triage_note: string; hidden: boolean
}

const props = defineProps<{ brand: string; version?: number }>()
const labels: Record<string, string> = {
  yandex: 'Яндекс.Карты', '2gis': '2ГИС', avito: 'Avito', otzovik: 'Отзовик',
  irecommend: 'IRecommend', google_maps: 'Google Maps', zoon: 'Zoon', flamp: 'Flamp', yell: 'Yell',
}
const rows = ref<Review[]>([])
const total = ref(0)
const offset = ref(0)
const platform = ref('')
const query = ref('')
const loading = ref(false)
const readError = ref('')
const limit = 30

async function load(append = false) {
  readError.value = ''
  loading.value = true
  try {
    const data = await $fetch<{ total: number; reviews: Review[] }>('/api/reviews', {
      query: { brand: props.brand, platform: platform.value || undefined,
        q: query.value || undefined, limit, offset: offset.value },
    })
    rows.value = append ? [...rows.value, ...data.reviews] : data.reviews
    total.value = data.total
  } catch {
    readError.value = 'Не удалось загрузить отзывы. Повторите попытку.'
  } finally {
    loading.value = false
  }
}
watch([() => props.brand, () => props.version, platform], () => {
  offset.value = 0
  void load()
}, { immediate: true })
let timer: ReturnType<typeof setTimeout>
watch(query, () => {
  clearTimeout(timer)
  timer = setTimeout(() => { offset.value = 0; void load() }, 250)
})
function more() {
  offset.value += limit
  void load(true)
}

const replyLabels = { saving: 'Сохраняем…', saved: 'Сохранено', error: 'Не сохранено' }
async function saveReplyText(url: string, reply: string, brandKey: string) {
  const row = rows.value.find(item => item.url === url)
  if (!row) throw new Error('Отзыв не найден')
  const result = await $fetch<{ reply: string; reply_at: string | null }>('/api/triage/reply', {
    method: 'PUT', query: { brand: brandKey }, body: { url, reply },
  })
  row.reply = result.reply
  row.reply_at = result.reply_at
}
const { states: replyStates, queue: queueReply, flush: flushReply } = useReplyDrafts(saveReplyText)
function replyLabel(url: string) {
  const state = replyStates.value[url]
  return state ? replyLabels[state] : ''
}

function shortDate(value: string | null) {
  if (!value) return 'дата неизвестна'
  const parsed = new Date(value.includes('T') ? value : value.replace(' ', 'T') + 'Z')
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleDateString('ru-RU')
}
</script>

<template>
  <section class="reviews">
    <div class="bar filters review-filters">
      <select v-model="platform" aria-label="Площадка отзывов">
        <option value="">Все площадки</option>
        <option v-for="(label, key) in labels" :key="key" :value="key">{{ label }}</option>
      </select>
      <input v-model.trim="query" maxlength="200" type="search" placeholder="Поиск по отзыву или автору" aria-label="Поиск отзывов">
      <span class="end">{{ formatNumber(total) }} {{ plural(total, 'отзыв', 'отзыва', 'отзывов') }}</span>
    </div>
    <p v-if="readError" role="alert" class="bad">{{ readError }} <button class="link" @click="load()">Повторить</button></p>
    <p v-else-if="loading && !rows.length" role="status">Загружаем отзывы…</p>
    <p v-else-if="!total">Отзывов пока нет. Подключите площадку отзывов и запустите сбор проекта.</p>
    <article v-for="row in rows" :key="row.url">
      <div class="meta">
        <b>{{ row.source }}</b>
        <span v-if="labels[row.platform] !== row.source" :class="'p-' + row.platform">{{ labels[row.platform] || row.platform }}</span>
        <span v-if="row.rating !== null" class="rating">★ {{ row.rating }}</span>
        <span class="end">{{ row.author }}</span>
      </div>
      <div class="mention-dates">
        <time v-if="row.published">Опубликовано: {{ row.published }}</time>
        <span v-else>Дата публикации неизвестна</span>
        <span>Обнаружено: {{ shortDate(row.found_at) }}</span>
      </div>
      <a :href="row.url" target="_blank" rel="noopener noreferrer">{{ row.title }}</a>
      <p v-if="row.body" class="excerpt">{{ row.body }}</p>
      <div class="bar reply">
        <input v-model="row.reply" maxlength="2000" placeholder="Черновик ответа" aria-label="Черновик ответа" @input="queueReply(row.url, row.reply, props.brand)">
        <button @click="flushReply(row.url, row.reply, props.brand)">Сохранить ответ</button>
        <small v-if="replyStates[row.url]" class="end">{{ replyLabel(row.url) }}</small>
        <small v-else-if="row.reply_at" class="end">Сохранён {{ shortDate(row.reply_at) }}</small>
      </div>
    </article>
    <p v-if="rows.length < total" class="bar pages">
      <button :disabled="loading" @click="more">{{ loading ? 'Загружаем…' : `Показать ещё ${Math.min(limit, total - rows.length)}` }}</button>
    </p>
  </section>
</template>
