<script setup lang="ts">
import { Pencil, Plus, Send, Trash2, X } from '@lucide/vue'

type Kind = 'new_mention' | 'keyword' | 'negative' | 'run_error'
type Rule = { id: number; brand: string; kind: Kind; value: string; channel: 'telegram'; destination: string; enabled: boolean; created: number }

const props = defineProps<{ brand: string; version?: number }>()
const rules = ref<Rule[]>([])
const loaded = ref(false)
const readError = ref('')
const message = ref('')
const pending = ref(false)
const delivering = ref(false)
const formOpen = ref(false)
const editing = ref<Rule | null>(null)
const form = ref(blank())
const draft = useFormDraft(form)
const draftRestored = ref(false)
const kinds: Record<Kind, string> = {
  new_mention: 'Новое упоминание', keyword: 'Ключевое слово',
  negative: 'Негативное упоминание', run_error: 'Ошибка сбора',
}

function blank() {
  return { kind: 'new_mention' as Kind, value: '', channel: 'telegram' as const, destination: '', enabled: true }
}
async function load() {
  readError.value = ''
  try {
    rules.value = await $fetch<Rule[]>('/api/alerts', { query: { brand: props.brand } })
    loaded.value = true
  } catch { readError.value = 'Не удалось загрузить правила оповещений.' }
}
watch([() => props.brand, () => props.version], load, { immediate: true })
function openNew() {
  editing.value = null
  draft.stop()
  form.value = blank()
  formOpen.value = true
  message.value = ''
  draftRestored.value = draft.restore(`signal.draft.alerts.${props.brand}`)
}
function openEdit(rule: Rule) {
  draft.stop()
  draftRestored.value = false
  editing.value = rule
  form.value = { kind: rule.kind, value: rule.value, channel: rule.channel, destination: rule.destination, enabled: rule.enabled }
  formOpen.value = true
  message.value = ''
}
async function save() {
  if (pending.value) return
  pending.value = true
  message.value = ''
  try {
    if (editing.value) await $fetch(`/api/alerts/${editing.value.id}`, { method: 'PUT', query: { brand: props.brand }, body: form.value })
    else await $fetch('/api/alerts', { method: 'POST', query: { brand: props.brand }, body: form.value })
    formOpen.value = false
    draft.clear()
    draftRestored.value = false
    message.value = 'Правило сохранено.'
    await load()
  } catch (error) {
    const detail = (error as { data?: { detail?: unknown } }).data?.detail
    message.value = typeof detail === 'string' ? detail : 'Не удалось сохранить правило.'
  } finally { pending.value = false }
}
async function remove(rule: Rule) {
  if (pending.value || !confirm('Удалить правило оповещения?')) return
  pending.value = true
  try {
    await $fetch(`/api/alerts/${rule.id}`, { method: 'DELETE', query: { brand: props.brand } })
    message.value = 'Правило удалено.'
    await load()
  } catch { message.value = 'Не удалось удалить правило.' }
  finally { pending.value = false }
}
async function deliver() {
  if (delivering.value || !confirm('Отправить все ожидающие оповещения в Telegram?')) return
  delivering.value = true
  message.value = ''
  try {
    const result = await $fetch<{ sent: number; failed: number; skipped: number }>('/api/alerts/deliver', { method: 'POST', query: { brand: props.brand } })
    message.value = `Доставлено: ${result.sent}, ошибок: ${result.failed}, пропущено: ${result.skipped}.`
  } catch { message.value = 'Не удалось доставить оповещения. Проверьте TELEGRAM_BOT_TOKEN.' }
  finally { delivering.value = false }
}
</script>

<template>
  <section aria-label="Оповещения">
    <div class="bar intro">
      <h2>Оповещения</h2>
      <div class="bar actions">
        <button class="outline" :disabled="delivering" @click="deliver"><Send />{{ delivering ? 'Отправляем…' : 'Доставить ожидающие' }}</button>
        <button class="primary" :aria-expanded="formOpen" @click="formOpen ? formOpen = false : openNew()">
          <component :is="formOpen ? X : Plus" />{{ formOpen ? 'Отмена' : 'Добавить правило' }}
        </button>
      </div>
    </div>
    <p class="hint">Правила срабатывают при сборе проекта. Доставка идёт в Telegram через бота сервера; получатель — chat id или @канал.</p>
    <form v-if="formOpen" class="alert-form" @submit.prevent="save">
      <small v-if="draftRestored" class="hint">Восстановлен несохранённый черновик.</small>
      <label>Событие<select v-model="form.kind"><option v-for="(label, kind) in kinds" :key="kind" :value="kind">{{ label }}</option></select></label>
      <label>Ключевое слово или фраза<input v-model="form.value" maxlength="200" :required="form.kind === 'keyword'" :disabled="form.kind !== 'keyword'" placeholder="Например, доставка"></label>
      <label>Получатель<input v-model.trim="form.destination" required maxlength="200" placeholder="123456789 или @channel"></label>
      <label class="check"><input v-model="form.enabled" type="checkbox">Правило включено</label>
      <button class="primary" :disabled="pending || !form.destination">{{ pending ? 'Сохраняем…' : editing ? 'Сохранить правило' : 'Добавить правило' }}</button>
    </form>
    <p v-if="message" role="status">{{ message }}</p>
    <div v-if="readError" class="bar bad"><span role="alert">{{ readError }}</span><button class="link" @click="load">Повторить</button></div>
    <p v-else-if="!loaded" role="status">Загружаем правила…</p>
    <template v-if="loaded">
      <div class="bar summary"><span role="status">{{ rules.length }} {{ plural(rules.length, 'правило', 'правила', 'правил') }}</span></div>
      <p v-if="!rules.length">Правил нет. Добавьте оповещение о новых или негативных упоминаниях.</p>
      <article v-for="rule in rules" :key="rule.id" class="rule-row">
        <div class="meta"><b>{{ kinds[rule.kind] }}</b><span v-if="rule.value">{{ rule.value }}</span><span>{{ rule.destination }}</span><span :class="rule.enabled ? 'enabled' : 'disabled'">{{ rule.enabled ? 'Включено' : 'Выключено' }}</span>
          <div class="end bar actions">
            <button class="outline" :aria-label="'Изменить правило ' + rule.id" @click="openEdit(rule)"><Pencil /></button>
            <button class="outline" :aria-label="'Удалить правило ' + rule.id" :disabled="pending" @click="remove(rule)"><Trash2 /></button>
          </div>
        </div>
      </article>
    </template>
  </section>
</template>

<style scoped>
.intro { justify-content:space-between; flex-wrap:wrap; margin-bottom:12px }
.intro h2 { font-size:18px; color:var(--ink); text-transform:none; letter-spacing:-.02em; margin:0 }
.intro .actions { flex-wrap:wrap }
.hint { font-size:13px; color:var(--muted); margin:0 0 16px }
.alert-form { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; margin:0 0 20px; padding:16px; border:1px solid var(--line); border-radius:12px }
.alert-form label { display:grid; gap:5px; font-size:13px; font-weight:650; color:var(--muted) }
.alert-form label.check { display:flex; align-items:center; gap:8px }
.alert-form select,.alert-form input { color:var(--ink); font-weight:500 }
.alert-form button { grid-column:1/-1 }
.rule-row { border-top:1px solid var(--line); padding:14px 0 }
.rule-row:first-of-type { border-top:0 }
.enabled { color:#1d6b3a; background:#e4f4e9 }
.disabled { color:#7a5200; background:#fdf3dd }
@media(max-width:620px) { .alert-form { grid-template-columns:minmax(0,1fr) } .alert-form button { grid-column:auto } }
</style>
