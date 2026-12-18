export default defineNuxtConfig({
  compatibilityDate: '2026-01-01',
  ssr: false,
  devtools: { enabled: false },
  app: { head: { title: 'Сигнал · Мониторинг брендов', htmlAttrs: { lang: 'ru' },
    meta: [{ name: 'description', content: 'Сигнал — локальный мониторинг упоминаний бренда в СМИ, соцсетях и отзывах: единая лента, источники и аналитика.' }],
    link: [{ rel: 'icon', href: '/signal.svg' }] } },
  css: ['@fontsource-variable/manrope', '~/style.css'],
  nitro: { devProxy: { '/api': { target: 'http://127.0.0.1:8000/api', changeOrigin: true } } },
})
