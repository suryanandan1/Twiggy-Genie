import { useEffect, useState } from 'react'

interface CountdownProps {
  seconds: number
  /** Called once, when no time is left. */
  onEnd: () => void
}

/** "4:32", counting down from the moment it appears. */
export default function Countdown({ seconds, onEnd }: CountdownProps) {
  const [end] = useState(() => performance.now() + seconds * 1000)
  const [left, setLeft] = useState(seconds)

  useEffect(() => {
    // Measured against a clock that never jumps: a sleeping tab skips ticks,
    // and the computer's own time may be wrong.
    const timer = setInterval(() => {
      setLeft(Math.max(0, Math.ceil((end - performance.now()) / 1000)))
    }, 500)
    return () => clearInterval(timer)
  }, [end])

  useEffect(() => {
    if (left === 0) onEnd()
  }, [left, onEnd])

  const minutes = Math.floor(left / 60)
  return (
    <span className="numbers">
      {minutes}:{String(left % 60).padStart(2, '0')}
    </span>
  )
}
