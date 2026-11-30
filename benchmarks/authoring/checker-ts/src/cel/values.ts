// The literal timestamps and durations that the checker parses before the expression runs.

const NANOS = 1_000_000_000n
const MIN_SECONDS = -62135596800n // 0001-01-01T00:00:00Z
const MAX_SECONDS = 253402300799n // 9999-12-31T23:59:59Z
const MAX_DURATION_SECONDS = 315576000000n

const RFC3339 =
  /^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]{1,9}))?(Z|[+-][0-9]{2}:[0-9]{2})$/
const DURATION_PART = /^([0-9]+(?:\.[0-9]+)?|\.[0-9]+)(h|ms|us|ns|m|s)/
const UNIT_NANOS: Record<string, bigint> = {
  h: 3600n * NANOS,
  m: 60n * NANOS,
  s: NANOS,
  ms: 1_000_000n,
  us: 1_000n,
  ns: 1n
}

function daysInMonth(year: number, month: number): number {
  if (month === 2) return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0 ? 29 : 28
  return [4, 6, 9, 11].includes(month) ? 30 : 31
}

// Days from 1970-01-01 to the given date of the proleptic Gregorian calendar.
function daysFromCivil(year: number, month: number, day: number): number {
  const y = month <= 2 ? year - 1 : year
  const era = Math.floor(y / 400)
  const yoe = y - era * 400
  const doy = Math.floor((153 * (month + (month > 2 ? -3 : 9)) + 2) / 5) + day - 1
  const doe = yoe * 365 + Math.floor(yoe / 4) - Math.floor(yoe / 100) + doy
  return era * 146097 + doe - 719468
}

/** The instant of an RFC 3339 date-time in nanoseconds since 1970, or null when it is not one. */
export function parseTimestamp(text: string): bigint | null {
  const match = RFC3339.exec(text)
  if (match === null) return null
  const [year, month, day, hour, minute, second] = match.slice(1, 7).map(Number) as [
    number,
    number,
    number,
    number,
    number,
    number
  ]
  if (year < 1 || month < 1 || month > 12 || day < 1 || day > daysInMonth(year, month)) return null
  if (hour > 23 || minute > 59 || second > 59) return null
  const zone = match[8] ?? 'Z'
  let offset = 0n
  if (zone !== 'Z') {
    const sign = zone.startsWith('+') ? 1n : -1n
    offset = sign * (BigInt(zone.slice(1, 3)) * 3600n + BigInt(zone.slice(4, 6)) * 60n)
  }
  const seconds =
    BigInt(daysFromCivil(year, month, day)) * 86400n + BigInt(hour * 3600 + minute * 60 + second) - offset
  const nanos = seconds * NANOS + BigInt((match[7] ?? '').padEnd(9, '0'))
  if (nanos < MIN_SECONDS * NANOS || nanos > MAX_SECONDS * NANOS + NANOS - 1n) return null
  return nanos
}

/** A duration such as `1h30m`, `90s` or `-1.5h` in nanoseconds, or null when it is not one. */
export function parseDuration(text: string): bigint | null {
  const negative = text.startsWith('-')
  const body = negative ? text.slice(1) : text
  if (body === '0') return 0n
  if (body === '') return null
  // The total is kept exact as numerator / 10^scale and truncated toward zero at the end.
  let numerator = 0n
  let scale = 0
  let rest = body
  while (rest !== '') {
    const match = DURATION_PART.exec(rest)
    if (match === null) return null
    const number = match[1] ?? ''
    const unit = UNIT_NANOS[match[2] ?? ''] ?? 0n
    const [whole = '', fraction = ''] = number.split('.')
    if (fraction.length > scale) {
      numerator *= 10n ** BigInt(fraction.length - scale)
      scale = fraction.length
    }
    const term = BigInt((whole || '0') + fraction) * unit * 10n ** BigInt(scale - fraction.length)
    numerator += term
    rest = rest.slice(match[0].length)
  }
  const nanos = numerator / 10n ** BigInt(scale)
  if (nanos > MAX_DURATION_SECONDS * NANOS + NANOS - 1n) return null
  return negative ? -nanos : nanos
}
