<script setup lang="ts">
import { LogIn, RefreshCw, Trash2 } from '@lucide/vue'

const props = defineProps<{ version?: number }>()

type ProfileState = 'missing' | 'needs_login' | 'ready' | 'expired' | 'blocked'
type ProfileInfo = {
  platform: string; state: ProfileState; message: string
  enrolled_at: number | null; last_checked_at: number | null; expires_at: number | null
}
type SourceRow = {
  key: string; name: string; category: string; packages: string[]; access: string[]
  status: 'connected' | 'planned'; login_url: string; note: string; profile: ProfileInfo
}

const rows = ref<SourceRow[]>([])
const loading = ref(true)
const error = ref('')
const message = ref('')
const pending = ref('')
const query = ref('')
const stateFilter = ref('all')
const categoryFilter = ref('all')
const stateLabels: Record<ProfileState, string> = {
  missing: 'Не создан', needs_login: 'Нужен вход', ready: 'Готов',
  expired: 'Сессия истекла', blocked: 'Ограничен',
}
const categoryLabels: Record<string, string> = {
  social: 'Соцсети', messenger: 'Мессенджеры', video: 'Видео', blog: 'Блоги',
  forum: 'Форумы', reviews: 'Отзывы', local: 'Геосервисы', marketplace: 'Маркетплейсы',
  appstore: 'Магазины приложений', microblog: 'Микроблоги', media: 'СМИ',
}
const accessLabels: Record<string, string> = {
  api: 'API', public_web: 'Публичный веб', browser_profile: 'Браузерный профиль',
  paid_api: 'Платный API', licensed_provider: 'Провайдер', rss: 'RSS',
}

const categories = computed(() => [...new Set(rows.value.map(row => row.category))])
const summary = computed(() => ({
  total: rows.value.length,
  ready: rows.value.filter(row => row.profile.state === 'ready').length,
  attention: rows.value.filter(row => ['needs_login', 'expired', 'blocked'].includes(row.profile.state)).length,
  missing: rows.value.filter(row => row.profile.state === 'missing').length,
}))
const visibleRows = computed(() => {
  const needle = query.value.trim().toLocaleLowerCase('ru-RU')
  return rows.value.filter(row => {
    const state = row.profile.state
    const matchesState = stateFilter.value === 'all'
      || (stateFilter.value === 'login' ? ['needs_login', 'expired', 'blocked'].includes(state) : state === stateFilter.value)
    const matchesCategory = categoryFilter.value === 'all' || row.category === categoryFilter.value
    const matchesQuery = !needle || `${row.name} ${row.key} ${row.note}`.toLocaleLowerCase('ru-RU').includes(needle)
    return matchesState && matchesCategory && matchesQuery
  })
})

async function load() {
  loading.value = true
  error.value = ''
  try {
    rows.value = await $fetch<SourceRow[]>('/api/browser-profiles')
  } catch {
    error.value = 'Не удалось загрузить список подключений.'
  } finally {
    loading.value = false
  }
}
onMounted(load)
watch(() => props.version, load)
function detailOf(event: unknown, fallback: string) {
  const detail = (event as { data?: { detail?: unknown } }).data?.detail
  return typeof detail === 'string' && detail ? detail : fallback
}
async function login(row: SourceRow) {
  if (pending.value) return
  pending.value = row.key
  message.value = ''
  try {
    const updated = await $fetch<SourceRow>(`/api/browser-profiles/${row.key}/login`, { method: 'POST' })
    rows.value = rows.value.map(item => item.key === row.key ? updated : item)
    message.value = `Профиль «${row.name}» готов к сбору.`
  } catch (event) {
    message.value = detailOf(event, `Не удалось открыть браузер для ${row.name}.`)
  } finally {
    pending.value = ''
  }
}
async function clear(row: SourceRow) {
  if (pending.value || !confirm(`Удалить отдельный браузерный профиль «${row.name}»? Cookies и вход будут потеряны.`)) return
  pending.value = row.key
  message.value = ''
  try {
    await $fetch(`/api/browser-profiles/${row.key}`, { method: 'DELETE', query: { confirm: true } })
    message.value = `Профиль «${row.name}» удалён.`
    await load()
  } catch (event) {
    message.value = detailOf(event, 'Не удалось удалить профиль.')
  } finally {
    pending.value = ''
  }
}
const date = (value: number | null) => value
  ? new Date(value * 1000).toLocaleString('ru-RU', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
  : '—'
</script>

<template>
  <section aria-label="Подключения и браузерные профили">
    <div class="bar intro">
      <div>
        <h2>Подключения и браузерные профили</h2>
        <p class="hint">Вход выполняется в отдельном браузере площадки. Войдите в аккаунт и закройте окно — профиль станет готов. Cookies хранятся только локально вне Git и не показываются в интерфейсе; капчи и ограничения не обходятся.</p>
      </div>
      <button class="outline" :disabled="loading || !!pending" @click="load"><RefreshCw :class="{spin:loading}" />Обновить</button>
    </div>
    <p v-if="error" class="bar bad"><span role="alert">{{ error }}</span><button class="link" @click="load">Повторить</button></p>
    <p v-else-if="loading" role="status">Загружаем подключения…</p>
    <template v-else>
      <div class="cards">
        <div><small>Площадок в списке</small><b>{{ summary.total }}</b></div>
        <div><small>Профилей готово</small><b>{{ summary.ready }}</b></div>
        <div><small>Требуют входа или ограничены</small><b>{{ summary.attention }}</b></div>
        <div><small>Профиль ещё не создан</small><b>{{ summary.missing }}</b></div>
      </div>
      <div class="filters">
        <label class="search"><span class="sr-only">Поиск площадки</span><input v-model="query" type="search" placeholder="Например, Rutube или отзывы" aria-label="Поиск площадки"></label>
        <label>Состояние входа<select v-model="stateFilter" aria-label="Состояние входа"><option value="all">Любое</option><option value="ready">Готов</option><option value="login">Нужен вход или ограничен</option><option value="missing">Не создан</option></select></label>
        <label>Категория<select v-model="categoryFilter" aria-label="Категория площадки"><option value="all">Все категории</option><option v-for="category in categories" :key="category" :value="category">{{ categoryLabels[category] || category }}</option></select></label>
      </div>
      <p class="list-count" role="status">Показано {{ visibleRows.length }} из {{ rows.length }}. Подключённые коннекторы отмечены отдельно от плановых: вход в профиль сам по себе не включает сбор площадки в проектах.</p>
      <p v-if="pending" class="notice" role="status">Открыто окно браузера для входа. Войдите в аккаунт и закройте окно браузера, чтобы профиль стал готов.</p>
      <p v-if="message" class="notice" role="status">{{ message }}</p>
      <p v-if="!visibleRows.length" class="notice">По этому запросу площадок нет. <button class="link" @click="query = ''; stateFilter = 'all'; categoryFilter = 'all'">Сбросить фильтры</button></p>
      <div v-else class="table-scroll" role="region" aria-label="Список браузерных профилей" tabindex="0">
        <table>
          <caption>Площадки и отдельные браузерные профили. Статус коннектора показывает, доступна ли площадка в текущем сборе.</caption>
          <thead><tr><th scope="col">Площадка</th><th scope="col">Категория</th><th scope="col">Доступ</th><th scope="col">Коннектор</th><th scope="col">Профиль</th><th scope="col">Вход</th><th scope="col"><span class="sr-only">Действия</span></th></tr></thead>
          <tbody>
            <tr v-for="row in visibleRows" :key="row.key">
              <td class="platform"><b>{{ row.name }}</b><small>{{ row.key }}<template v-if="row.note"> · {{ row.note }}</template></small></td>
              <td>{{ categoryLabels[row.category] || row.category }}</td>
              <td><span v-for="mode in row.access" :key="mode" class="access">{{ accessLabels[mode] || mode }}</span></td>
              <td><span :class="row.status === 'connected' ? 'connector connected' : 'connector planned'">{{ row.status === 'connected' ? 'Подключён' : 'В плане' }}</span></td>
              <td>
                <span class="profile-state" :class="'state-' + row.profile.state">{{ stateLabels[row.profile.state] || row.profile.state }}</span>
                <small class="profile-message">{{ row.profile.message }}</small>
                <small v-if="row.profile.enrolled_at" class="profile-date">Вход: {{ date(row.profile.enrolled_at) }}</small>
                <small v-if="row.profile.expires_at" class="profile-date">До: {{ date(row.profile.expires_at) }}</small>
              </td>
              <td class="actions">
                <button class="outline" :disabled="!!pending" :aria-label="`Войти в профиль ${row.name} (откроется окно браузера)`" @click="login(row)">
                  <LogIn />{{ pending === row.key ? 'Ожидаем вход…' : (row.profile.state === 'ready' ? 'Войти заново' : 'Войти') }}
                </button>
                <button v-if="row.profile.state !== 'missing'" class="outline" :disabled="!!pending" :aria-label="`Удалить профиль ${row.name}`" @click="clear(row)"><Trash2 /></button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </section>
</template>

<style scoped>
.intro { justify-content:space-between; align-items:flex-start; gap:16px; flex-wrap:wrap; margin-bottom:12px }
.intro h2 { margin:0 0 4px; font-size:17px; text-transform:none; letter-spacing:-.02em; color:var(--ink) }
.hint { max-width:760px; margin:0; color:var(--muted); font-size:13px; line-height:1.5 }
.filters { grid-template-columns:minmax(0,2fr) minmax(0,1fr) minmax(0,1fr); margin-top:12px }
.filters .search { position:relative }
.filters label { display:grid; gap:5px; font-size:12px; color:var(--muted); font-weight:650 }
.filters input, .filters select { width:100%; min-width:0; padding:9px 10px; font-size:13px; color:var(--ink); background:#fff; border:1px solid var(--line,#dce5e6); border-radius:8px }
.list-count { margin:10px 0; font-size:12px; color:var(--muted) }
.table-scroll { overflow-x:auto; max-width:100%; border:1px solid var(--line,#dce5e6); border-radius:8px; background:#fff }
table { min-width:900px; width:100%; border-collapse:collapse; font-size:13px }
th { background:#f8fafc; color:var(--muted); font-size:11px; font-weight:650; white-space:nowrap }
th, td { padding:11px 12px; border-bottom:1px solid var(--line,#dce5e6); text-align:left; vertical-align:top }
tbody tr:hover { background:#f8fafb }
.platform { min-width:170px; max-width:260px; overflow-wrap:anywhere }
.platform b { display:block }
.platform small { display:block; margin-top:3px; color:var(--muted); font-size:11px; line-height:1.4 }
.access { display:inline-block; margin:0 4px 4px 0; padding:2px 6px; border-radius:5px; background:#eef4f4; color:#31565b; font-size:11px; white-space:nowrap }
.connector { display:inline-block; padding:3px 7px; border-radius:6px; font-size:11px; font-weight:700; white-space:nowrap }
.connector.connected { background:#e1f1ec; color:#005b51 }
.connector.planned { background:#f1f3f5; color:#576675 }
.profile-state { display:inline-block; padding:3px 7px; border-radius:6px; font-size:11px; font-weight:750; white-space:nowrap }
.state-ready { background:#e1f1ec; color:#005b51 }
.state-missing { background:#eef1f2; color:#4a5b60 }
.state-needs_login, .state-expired { background:#fff5df; color:#7c5207 }
.state-blocked { background:#fbe9e6; color:#8f2f22 }
.profile-message, .profile-date { display:block; margin-top:4px; color:var(--muted); font-size:11px; line-height:1.4; max-width:230px; overflow-wrap:anywhere }
.actions { display:flex; flex-wrap:wrap; gap:6px; min-width:170px }
.actions button { display:inline-flex; align-items:center; gap:5px; min-height:38px; padding:8px 9px; font-size:12px; white-space:nowrap }
@media(max-width:700px) {
  .filters { grid-template-columns:minmax(0,1fr) minmax(0,1fr) }
  .filters label:first-child { grid-column:1/-1 }
}
</style>
