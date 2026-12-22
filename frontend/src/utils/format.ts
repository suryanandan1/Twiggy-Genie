// Project rule: users see Indian rupees and Indian Standard Time.

const inrFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
})

/** 2000 -> "₹2,000", 149.5 -> "₹149.5", 150000 -> "₹1,50,000" */
export function formatInr(amount: number): string {
  return inrFormatter.format(amount)
}

const istTimeFormatter = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/** A Date (or ISO string from the API, which is UTC) -> "17:30 IST" */
export function formatIstTime(value: Date | string): string {
  const date = typeof value === 'string' ? new Date(value) : value
  return `${istTimeFormatter.format(date)} IST`
}
