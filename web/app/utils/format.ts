const numberFormat = new Intl.NumberFormat('ru-RU')

/** Локализованное число для счётчиков; пустое значение — прочерк. */
export function formatNumber(value: number | null | undefined) {
  return value === null || value === undefined ? '—' : numberFormat.format(value)
}
