import { useEffect, useState } from 'react'

import { fetchHealth } from '../services/api'

type Connection =
  | { state: 'checking' }
  | { state: 'connected'; service: string }
  | { state: 'unavailable'; detail: string }

export function ConnectionStatus() {
  const [connection, setConnection] = useState<Connection>({ state: 'checking' })

  useEffect(() => {
    let active = true

    fetchHealth()
      .then(({ service }) => {
        if (active) {
          setConnection({ state: 'connected', service })
        }
      })
      .catch((error: unknown) => {
        if (active) {
          const detail =
            error instanceof Error ? error.message : 'The API could not be reached.'
          setConnection({ state: 'unavailable', detail })
        }
      })

    return () => {
      active = false
    }
  }, [])

  const isConnected = connection.state === 'connected'
  const isUnavailable = connection.state === 'unavailable'
  const label = isConnected
    ? 'Connected'
    : isUnavailable
      ? 'Unavailable'
      : 'Checking'
  const detail =
    connection.state === 'connected'
      ? connection.service
      : connection.state === 'unavailable'
        ? connection.detail
        : 'Checking the local API'

  return (
    <aside className="connection-card" aria-live="polite">
      <p className="connection-heading">Backend API</p>
      <div className="connection-status">
        <span
          className={`status-dot${isConnected ? ' status-dot--online' : ''}${
            isUnavailable ? ' status-dot--offline' : ''
          }`}
          aria-hidden="true"
        />
        <span>{label}</span>
      </div>
      <p className="connection-detail">{detail}</p>
    </aside>
  )
}
