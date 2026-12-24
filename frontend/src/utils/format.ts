// Project rule: users see Indian rupees and Indian Standard Time.

function inrFormatter(decimals: number): Intl.NumberFormat {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })
}
const wholeRupees = inrFormatter(0)
const rupeesAndPaise = inrFormatter(2)

/** 2000 -> "₹2,000", 149.5 -> "₹149.50", 150000 -> "₹1,50,000" */
export function formatInr(amount: number): string {
  return (Number.isInteger(amount) ? wholeRupees : rupeesAndPaise).format(amount)
}

const istTimeFormatter = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/** A Date (or ISO string from the API) -> "17:30 IST" */
export function formatIstTime(value: Date | string): string {
  return `${istTimeFormatter.format(new Date(value))} IST`
}

const istDateFormatter = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  day: 'numeric',
  month: 'short',
})

/** "22 Dec, 17:30 IST" */
export function formatIstDateTime(value: Date | string): string {
  return `${istDateFormatter.format(new Date(value))}, ${formatIstTime(value)}`
}

/** plural(1, 'dish', 'dishes') -> "1 dish" */
export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count.toLocaleString('en-IN')} ${count === 1 ? one : many}`
}
