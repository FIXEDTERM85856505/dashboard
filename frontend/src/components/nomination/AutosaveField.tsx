import { useCallback, useEffect, useRef, useState } from 'react'
import { updateNomination, type UpdateNominationPayload } from '../../api/nominations'
import styles from './NominationEditor.module.css'

type SaveStatus = 'saved' | 'saving' | 'error'

interface AutosaveFieldProps {
  nominationId: string
  field: 'manual_input' | 'nomination_note'
  initialValue: string
  initialVersion: number
  label: string
  onChanged: () => Promise<void>
  multiline?: boolean
  maxLength: number
  calibrationYear?: number
}

export function AutosaveField({
  nominationId,
  field,
  initialValue,
  initialVersion,
  label,
  onChanged,
  multiline = false,
  maxLength,
  calibrationYear,
}: AutosaveFieldProps) {
  const [value, setValue] = useState(initialValue)
  const [status, setStatus] = useState<SaveStatus>('saved')
  const valueRef = useRef(initialValue)
  const savedRef = useRef(initialValue)
  const inFlightRef = useRef(false)
  const versionRef = useRef(initialVersion)
  const queuedRef = useRef(false)
  const requestSequenceRef = useRef(0)
  const flushRef = useRef<() => Promise<void>>(async () => undefined)

  useEffect(() => {
    if (valueRef.current === savedRef.current) {
      valueRef.current = initialValue
      savedRef.current = initialValue
      setValue(initialValue)
      versionRef.current = initialVersion
    }
  }, [initialValue, initialVersion])

  const flush = useCallback(async () => {
    if (inFlightRef.current) {
      queuedRef.current = true
      return
    }

    const rawValue = valueRef.current
    const normalizedValue = rawValue.trim()
    if (field === 'manual_input' && !normalizedValue) {
      setStatus('error')
      return
    }
    const payloadValue = field === 'nomination_note' ? normalizedValue || null : normalizedValue
    if (payloadValue === savedRef.current) {
      setStatus('saved')
      return
    }

    inFlightRef.current = true
    queuedRef.current = false
    const sequence = ++requestSequenceRef.current
    setStatus('saving')
    try {
      const payload = {
        [field]: payloadValue,
        version: versionRef.current,
        ...(field === "nomination_note" && calibrationYear ? { calibration_year: calibrationYear } : {}),
      } as UpdateNominationPayload
      const saved = await updateNomination(nominationId, payload)
      versionRef.current = saved.version
      savedRef.current = payloadValue ?? ''
      if (sequence === requestSequenceRef.current && valueRef.current.trim() === normalizedValue) {
        setValue(normalizedValue)
        valueRef.current = normalizedValue
        setStatus('saved')
      }
      await onChanged()
    } catch {
      if (sequence === requestSequenceRef.current) {
        setStatus('error')
      }
    } finally {
      inFlightRef.current = false
      if (queuedRef.current || valueRef.current.trim() !== normalizedValue) {
        queuedRef.current = false
        void flushRef.current()
      }
    }
  }, [calibrationYear, field, nominationId, onChanged])
  flushRef.current = flush

  useEffect(() => {
    if (value.trim() === savedRef.current) {
      return
    }
    const timer = window.setTimeout(() => void flushRef.current(), 800)
    return () => window.clearTimeout(timer)
  }, [value])

  const commonProps = {
    value,
    maxLength,
    'aria-label': label,
    onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      valueRef.current = event.target.value
      setValue(event.target.value)
      if (status === 'error') {
        setStatus('saving')
      }
    },
    onBlur: () => void flushRef.current(),
  }

  return (
    <div className={styles.autosaveField}>
      {multiline ? <textarea {...commonProps} rows={2} /> : <input {...commonProps} />}
      <span
        className={status === 'error' ? styles.saveError : styles.saveStatus}
        aria-live="polite"
      >
        {status === 'saving' ? 'Saving' : status === 'error' ? 'Save failed' : 'Saved'}
      </span>
      {status === 'error' && (
        <button type="button" className={styles.retryButton} onClick={() => void flushRef.current()}>
          Retry
        </button>
      )}
    </div>
  )
}
