/** The server's budget message without its last sentence, which is about the API. */
export function budgetReason(message: string): string {
  return message.split(' To spend more')[0]
}

/**
 * A round amount that would cover the total named in the server's message, or
 * null if it names none. It only pre-fills a field that the user must approve;
 * the server decides with its own numbers.
 */
export function suggestedBudget(message: string): number | null {
  const total = /₹([\d,]+(?:\.\d+)?)/.exec(message)?.[1]
  return total ? Math.ceil(Number(total.replaceAll(',', '')) / 50) * 50 : null
}
