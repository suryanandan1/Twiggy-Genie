import { ApiError } from '../api/client'
import type { FieldErrorDetail } from '../types/api'

/** The sentence to show for any failure. Backend messages are written for users. */
export function errorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return 'Something went wrong. Please try again.'
  if (error.code === 'rate_limited' && error.retryAfterSeconds) {
    return `Too many attempts. Try again in ${waitText(error.retryAfterSeconds)}.`
  }
  return error.message
}

export function errorCode(error: unknown): string | null {
  return error instanceof ApiError ? error.code : null
}

function waitText(seconds: number): string {
  if (seconds < 90) return `${seconds} seconds`
  return `${Math.ceil(seconds / 60)} minutes`
}

function isFieldError(value: unknown): value is FieldErrorDetail {
  return typeof value === 'object' && value !== null && 'field' in value && 'message' in value
}

/** The validation library's wording, as a sentence that makes sense under an input. */
function plainWords(message: string): string {
  const text = message
    .replace(/^Value error, /, '')
    .replace(/^Field required$/, 'Please fill this in')
    .replace(/^String should have/, 'Use')
    .replace(/^(Input|Value) should be/, 'This must be')
    .replace(/^(?=is |must )/, 'This ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/**
 * The backend's field errors, by input name, to show next to the inputs:
 * {field: "body.address.pincode", message: "Value error, must be …"}
 * becomes {"address.pincode": "This must be …"}.
 */
export function fieldErrors(error: unknown): Record<string, string> {
  const result: Record<string, string> = {}
  if (!(error instanceof ApiError)) return result
  for (const detail of (error.details ?? []).filter(isFieldError)) {
    const name = detail.field.replace(/^(body|query|path)\.?/, '')
    if (name && !(name in result)) result[name] = plainWords(detail.message)
  }
  return result
}
