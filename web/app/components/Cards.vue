<script setup lang="ts">
import { Download, Pencil, Plus, Search, Trash2, Upload, X } from '@lucide/vue'

type Status = 'active' | 'paused' | 'duplicate'
type Card = {
  id: number; brand: string; name: string; address: string; phone: string; website: string
  platform: string; platform_id: string; status: Status; rating: number | null
  reviews: number | null; checked: number | null; note: string
}
type Duplicate = { left: Card; right: Card; reason: string }

const props = defineProps<{ brand: string; version?: number }>()
const rows = ref<Card[]>([])
const duplicates = ref<Duplicate[]>([])
const query = ref('')
const status = ref('')
const loaded = ref(false)
const readError = ref('')
const message = ref('')
const pending = ref(false)
const formOpen = ref(false)
const editing = ref<Card | null>(null)
const form = ref(blank())
const draft = useFormDraft(form)
const draftRestored = ref(false)

function blank() {
  return { name: '', address: '', phone: '', website: '', platform: '', platform_id: '',
    status: 'active' as Status, rating: null as number | null, reviews: 0, note: '' }
}
async function load() {
  readError.value = ''
  try {
    const [items, pairs] = await Promise.all([
      $fetch<Card[]>('/api/cards', { query: { brand: props.brand, query: query.value, status: status.value } }),
      $fetch<Duplicate[]>('/api/cards/duplicates', { query: { brand: props.brand } }),
    ])
    rows.value = items
    duplicates.value = pairs
    loaded.value = true
  } catch {
    readError.value = 'Не удалось загрузить карточки. Повторите попытку.'
  }
}
watch([() => props.brand, () => props.version, query, status], load, { immediate: true })
function openNew() {
  editing.value = null
  draft.stop()
  form.value = blank()
  formOpen.value = true
  message.value = ''
  draftRestored.value = draft.restore(`signal.draft.cards.${props.brand}`)
}
function openEdit(card: Card) {
  draft.stop()
  draftRestored.value = false
  editing.value = card
  form.value = { name: card.name, address: card.address, phone: card.phone, website: card.website,
    platform: card.platform, platform_id: card.platform_id, status: card.status,
    rating: card.rating, reviews: card.reviews ?? 0, note: card.note }
  formOpen.value = true
  message.value = ''
}
async function save() {
  if (pending.value) return
  pending.value = true
  message.value = ''
  try {
    const body = { ...form.value, rating: typeof form.value.rating === 'number' ? form.value.rating : null,
      reviews: Number(form.value.reviews) || 0 }
    if (editing.value) await $fetch(`/api/cards/${editing.value.id}`, { method: 'PUT', query: { brand: props.brand }, body })
    else await $fetch('/api/cards', { method: 'POST', query: { brand: props.brand }, body })
    formOpen.value = false
    draft.clear()
    draftRestored.value = false
    message.value = editing.value ? 'Карточка сохранена.' : 'Карточка добавлена.'
    await load()
  } catch (error) {
    const detail = (error as { data?: { detail?: unknown } }).data?.detail
    message.value = typeof detail === 'string' ? detail : 'Не удалось сохранить карточку.'
  } finally { pending.value = false }
}
async function remove(card: Card) {
  if (pending.value || !confirm(`Удалить карточку «${card.name}»?`)) return
  pending.value = true
  try {
    await $fetch(`/api/cards/${card.id}`, { method: 'DELETE', query: { brand: props.brand } })
    message.value = 'Карточка удалена.'
    await load()
  } catch { message.value = 'Не удалось удалить карточку.' }
  finally { pending.value = false }
}
function download(text: string, filename: string) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob(['\ufeff' + text], { type: 'text/csv;charset=utf-8' }))
  link.download = filename
  link.click()
  URL.revokeObjectURL(link.href)
}
async function exportCsv() {
  try {
    const result = await $fetch<{ filename: string; csv: string }>('/api/cards/export', { query: { brand: props.brand } })
    download(result.csv, result.filename)
  } catch { message.value = 'Не удалось выгрузить карточки.' }
}
async function importCsv(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  try {
    const result = await $fetch<{ added: number; updated: number; skipped: number }>('/api/cards/import', {
      method: 'POST', query: { brand: props.brand }, body: { csv: await file.text() },
    })
    message.value = `Импорт: добавлено ${result.added}, обновлено ${result.updated}, пропущено ${result.skipped}.`
    await load()
  } catch { message.value = 'Не удалось импортировать CSV.' }
  finally { input.value = '' }
}
</script>

<template>
  <section aria-label="Карточки компаний">
    <div class="bar intro">
      <h2>Карточки компаний</h2>
      <div class="bar actions">
        <button class="outline" @click="exportCsv"><Download />CSV</button>
        <label class="outline upload">Импорт<input type="file" accept=".csv,text/csv" @change="importCsv"></label>
        <button class="primary" :aria-expanded="formOpen" @click="formOpen ? formOpen = false : openNew()">
          <component :is="formOpen ? X : Plus" />{{ formOpen ? 'Отмена' : 'Добавить карточку' }}
        </button>
      </div>
    </div>
    <form v-if="formOpen" class="card-form" @submit.prevent="save">
      <small v-if="draftRestored" class="hint">Восстановлен несохранённый черновик.</small>
      <label>Название<input v-model.trim="form.name" required maxlength="120" placeholder="ООО «Сигнал»"></label>
      <label>Адрес<input v-model="form.address" maxlength="300" placeholder="Город, улица, дом"></label>
      <label>Телефон<input v-model="form.phone" maxlength="40" inputmode="tel"></label>
      <label>Сайт<input v-model="form.website" maxlength="500" inputmode="url" placeholder="https://"></label>
      <label>Площадка<input v-model="form.platform" maxlength="40" placeholder="yandex, 2gis, avito"></label>
      <label>ID на площадке<input v-model="form.platform_id" maxlength="120"></label>
      <label>Статус<select v-model="form.status"><option value="active">Активна</option><option value="paused">На паузе</option><option value="duplicate">Дубль</option></select></label>
      <label>Рейтинг<input v-model.number="form.rating" type="number" min="0" max="5" step="0.1"></label>
      <label>Отзывов<input v-model.number="form.reviews" type="number" min="0"></label>
      <label class="wide">Заметка<input v-model="form.note" maxlength="1000" placeholder="Что важно помнить об этой карточке"></label>
      <button class="primary" :disabled="pending || !form.name">{{ pending ? 'Сохраняем…' : editing ? 'Сохранить карточку' : 'Добавить карточку' }}</button>
    </form>
    <div v-if="duplicates.length" class="duplicates" role="status">
      <b>Возможные дубли</b>
      <span v-for="pair in duplicates" :key="pair.left.id + '-' + pair.right.id">{{ pair.left.name }} ↔ {{ pair.right.name }} · {{ pair.reason }}</span>
    </div>
    <p v-if="message" role="status">{{ message }}</p>
    <div class="filters">
      <label><Search/><input v-model="query" type="search" aria-label="Найти карточку" placeholder="Название, адрес, телефон"></label>
      <select v-model="status" aria-label="Статус карточки"><option value="">Все статусы</option><option value="active">Активные</option><option value="paused">На паузе</option><option value="duplicate">Дубли</option></select>
    </div>
    <div v-if="readError" class="bar bad"><span role="alert">{{ readError }}</span><button class="link" @click="load">Повторить</button></div>
    <p v-else-if="!loaded" role="status">Загружаем карточки…</p>
    <template v-if="loaded">
      <div class="bar summary"><span role="status">{{ rows.length }} {{ plural(rows.length, 'карточка', 'карточки', 'карточек') }}</span></div>
      <p v-if="!rows.length">Карточек нет. Добавьте филиал, магазин или площадку.</p>
      <article v-for="card in rows" :key="card.id" class="card-row">
        <div class="meta"><b>{{ card.name }}</b><span v-if="card.platform">{{ card.platform }}</span><span :class="'status-' + card.status">{{ card.status === 'active' ? 'Активна' : card.status === 'paused' ? 'На паузе' : 'Дубль' }}</span>
          <div class="end bar actions">
            <button class="outline" :aria-label="'Изменить ' + card.name" @click="openEdit(card)"><Pencil /></button>
            <button class="outline" :aria-label="'Удалить ' + card.name" :disabled="pending" @click="remove(card)"><Trash2 /></button>
          </div>
        </div>
        <p class="card-lines">
          <span v-if="card.address">{{ card.address }}</span>
          <span v-if="card.phone">{{ card.phone }}</span>
          <a v-if="card.website" :href="card.website" target="_blank" rel="noopener noreferrer">{{ card.website }}</a>
          <span v-if="card.rating != null">Рейтинг: {{ card.rating }}</span>
          <span v-if="card.reviews">Отзывов: {{ card.reviews }}</span>
        </p>
        <p v-if="card.note" class="card-note">{{ card.note }}</p>
      </article>
    </template>
  </section>
</template>

<style scoped>
.intro { justify-content:space-between; flex-wrap:wrap; margin-bottom:16px }
.intro h2 { font-size:18px; color:var(--ink); text-transform:none; letter-spacing:-.02em; margin:0 }
.intro .actions { flex-wrap:wrap }
.upload { display:inline-flex; align-items:center; gap:8px; padding:10px 13px; border-radius:9px; font-weight:700; font-size:14px; cursor:pointer }
.upload input { position:absolute; width:1px; height:1px; opacity:0 }
.card-form { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; margin:0 0 20px; padding:16px; border:1px solid var(--line); border-radius:12px }
.card-form label { display:grid; gap:5px; font-size:13px; font-weight:650; color:var(--muted) }
.card-form input,.card-form select { color:var(--ink); font-weight:500 }
.card-form .wide,.card-form button { grid-column:1/-1 }
.duplicates { display:grid; gap:4px; margin:0 0 16px; padding:12px 14px; border-radius:10px; background:#fff8e8; border:1px solid #ecd9a8; font-size:13px }
.duplicates b { color:#7a5200 }
.card-row { border-top:1px solid var(--line); padding:14px 0 }
.card-row:first-of-type { border-top:0 }
.card-lines { display:flex; flex-wrap:wrap; gap:4px 14px; margin:4px 0 0; font-size:13px; color:var(--muted) }
.card-note { margin:6px 0 0; font-size:13px }
.status-active { color:#1d6b3a; background:#e4f4e9 }
.status-paused { color:#7a5200; background:#fdf3dd }
.status-duplicate { color:#8f2f22; background:#fbe9e6 }
@media(max-width:620px) { .card-form { grid-template-columns:minmax(0,1fr) } .card-form .wide,.card-form button { grid-column:auto } }
</style>
