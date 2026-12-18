/** Русское склонение: plural(1, 'отзыв', 'отзыва', 'отзывов') → «отзыв». */
export function plural(count: number, one: string, few: string, many: string) {
  const abs = Math.abs(count) % 100
  const last = abs % 10
  if (abs > 10 && abs < 20) return many
  if (last > 1 && last < 5) return few
  if (last === 1) return one
  return many
}
