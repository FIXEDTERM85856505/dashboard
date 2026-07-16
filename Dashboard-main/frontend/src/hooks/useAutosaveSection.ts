import { useCallback, useEffect, useRef, useState } from 'react'

export type AutosaveStatus = 'saved' | 'saving' | 'error'

export function useAutosaveSection<T extends object>(
  initialValue: T,
  save: (value: T) => Promise<T>,
) {
  const [value, setValueState] = useState(initialValue)
  const [status, setStatus] = useState<AutosaveStatus>('saved')
  const valueRef = useRef(initialValue)
  const savedRef = useRef(JSON.stringify(initialValue))
  const inFlightRef = useRef(false)
  const queuedRef = useRef(false)
  const flushRef = useRef<() => Promise<void>>(async () => undefined)

  useEffect(() => {
    if (JSON.stringify(valueRef.current) === savedRef.current) {
      valueRef.current = initialValue
      savedRef.current = JSON.stringify(initialValue)
      setValueState(initialValue)
      setStatus('saved')
    }
  }, [initialValue])

  const setValue = useCallback((next: T | ((current: T) => T)) => {
    setValueState((current) => {
      const resolved = typeof next === 'function' ? next(current) : next
      valueRef.current = resolved
      return resolved
    })
  }, [])

  const flush = useCallback(async () => {
    const serialized = JSON.stringify(valueRef.current)
    if (serialized === savedRef.current) {
      setStatus('saved')
      return
    }
    if (inFlightRef.current) {
      queuedRef.current = true
      return
    }
    inFlightRef.current = true
    queuedRef.current = false
    const pendingValue = valueRef.current
    setStatus('saving')
    try {
      const saved = await save(pendingValue)
      savedRef.current = JSON.stringify(saved)
      if (JSON.stringify(valueRef.current) === JSON.stringify(pendingValue)) {
        valueRef.current = saved
        setValueState(saved)
        setStatus('saved')
      }
    } catch {
      setStatus('error')
    } finally {
      inFlightRef.current = false
      if (queuedRef.current || JSON.stringify(valueRef.current) !== serialized) {
        queuedRef.current = false
        void flushRef.current()
      }
    }
  }, [save])
  flushRef.current = flush

  const serializedValue = JSON.stringify(value)
  useEffect(() => {
    if (serializedValue === savedRef.current) {
      return
    }
    const timer = window.setTimeout(() => void flushRef.current(), 800)
    return () => window.clearTimeout(timer)
  }, [serializedValue])

  return {
    value,
    setValue,
    status,
    flush,
    dirty: serializedValue !== savedRef.current,
  }
}
