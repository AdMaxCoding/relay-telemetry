import { useState, useEffect } from 'react'
import {
  BatteryMedium,
  Timer,
  Gauge,
  Activity,
  Thermometer,
  Zap,
  Cpu,
  MemoryStick,
  HardDrive,
  Clock,
  Network,
  CircleAlert,
  Layers,
} from 'lucide-react'

export const sources = {
  'vehicle-01': {
    name: 'Vehicle 01',
    metrics: ['speed_kmh', 'motor_rpm', 'temp_c', 'charge_pct', 'voltage_v'],
  },
  'host-01': { name: 'System host', metrics: ['cpu_pct', 'memory_pct', 'disk_pct', 'uptime_h'] },
  'server-01': { name: 'HTTP server', metrics: ['requests_s', 'latency_ms', 'queue_depth', 'errors_s'] },
} as const
export type Source = keyof typeof sources
type Metric = {
  name: string
  unit: string
  color: string
  icon: typeof Gauge
  gap: number
  digits: number
}
export const metrics: Record<string, Metric> = {
  speed_kmh: { name: 'Vehicle speed', unit: 'km/h', color: '#ed571f', icon: Gauge, gap: 450, digits: 1 },
  motor_rpm: { name: 'Motor speed', unit: 'rpm', color: '#4169df', icon: Activity, gap: 450, digits: 0 },
  temp_c: {
    name: 'Motor temperature',
    unit: '°C',
    color: '#9351cc',
    icon: Thermometer,
    gap: 850,
    digits: 1,
  },
  charge_pct: {
    name: 'Battery charge',
    unit: '%',
    color: '#098879',
    icon: BatteryMedium,
    gap: 2200,
    digits: 1,
  },
  voltage_v: { name: 'Battery voltage', unit: 'V', color: '#988031', icon: Zap, gap: 850, digits: 1 },
  cpu_pct: { name: 'CPU usage', unit: '%', color: '#ed571f', icon: Cpu, gap: 2600, digits: 1 },
  memory_pct: {
    name: 'Memory usage',
    unit: '%',
    color: '#4169df',
    icon: MemoryStick,
    gap: 2600,
    digits: 1,
  },
  disk_pct: { name: 'Disk usage', unit: '%', color: '#9351cc', icon: HardDrive, gap: 2600, digits: 1 },
  uptime_h: { name: 'Uptime', unit: 'h', color: '#098879', icon: Clock, gap: 2600, digits: 1 },
  requests_s: { name: 'Requests', unit: 'req/s', color: '#ed571f', icon: Network, gap: 2600, digits: 1 },
  latency_ms: { name: 'Response time', unit: 'ms', color: '#4169df', icon: Timer, gap: 2600, digits: 1 },
  queue_depth: {
    name: 'Active work',
    unit: 'jobs',
    color: '#9351cc',
    icon: Layers,
    gap: 2600,
    digits: 0,
  },
  errors_s: {
    name: 'Server errors',
    unit: 'err/s',
    color: '#098879',
    icon: CircleAlert,
    gap: 2600,
    digits: 1,
  },
}
export type Reading = {
  source_id: string
  metric: string
  seq: number
  run_id: string
  value: number
  observed_at: string
  received_at: string
}
export type Point = { x: number; y: number }
export type Incident = {
  id: string
  source_id: string
  run_id: string
  rule: string
  started_at: string
  ended_at: string | null
}
export type Controls = {
  profile: string
  loss: boolean
  heat: boolean
  pause: boolean
  record: string | null
}
export type Status = {
  now: number
  online: boolean
  controls: Controls
  bus: string
  total: number
  rate: number
  queued: number
  invalid: number
  quarantined: number
  dropped: number
  incidents: Incident[]
  database: string
  run: string
  external: boolean
}
export type Trace = {
  duration: number
  timeout: number
  speeds: number[][]
  rejected: number
  events: { title: string; ms: number; opened: boolean }[]
}
export type Capture = { id: string; created: number; duration: number; ticks: number }
type Packet = { status?: Status; snapshot?: Reading[]; delta?: Reading[] }
export const val = (n: number | undefined, digits = 0) =>
  n == null
    ? '–'
    : n.toLocaleString('en-CA', { minimumFractionDigits: digits, maximumFractionDigits: digits })
export const clock = (ms: number) => new Date(ms).toLocaleTimeString('en-GB', { hour12: false })
export const dateTime = (ms: number) =>
  new Date(ms).toLocaleString('en-CA', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  })
export const points = (data: Reading[], metric: string, source: string) =>
  data
    .filter((r) => r.metric === metric && r.source_id === source)
    .map((r) => ({ x: Date.parse(r.observed_at), y: r.value }))
export async function api<T>(url: string, body?: unknown): Promise<T> {
  const response = await fetch(
    '/v1/' + url,
    body === undefined
      ? {}
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) },
  )
  if (!response.ok) {
    const info = await response.json().catch(() => ({}))
    throw Error(
      typeof info.detail === 'string' ? info.detail : 'Request failed (' + response.status + ')',
    )
  }
  return response.json()
}
export function useTelemetry() {
  const [status, setStatus] = useState<Status>()
  const [readings, setReadings] = useState<Reading[]>([])
  const [connected, setConnected] = useState(false)
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    let ws: WebSocket,
      timer: number,
      active = true,
      updated = Date.now()
    const rows = new Map<string, Reading>()
    let changed = true
    function connect() {
      updated = Date.now()
      ws = new WebSocket(
        (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/v1/live',
      )
      ws.onmessage = (e) => {
        const message: Packet = JSON.parse(e.data)
        updated = Date.now()
        setConnected(true)
        if (message.status) setStatus(message.status)
        if (message.snapshot) rows.clear()
        for (const r of message.snapshot || message.delta || []) {
          rows.set(r.source_id + '/' + r.run_id + '/' + r.seq, r)
          changed = true
        }
      }
      ws.onclose = () => {
        setConnected(false)
        if (active) timer = window.setTimeout(connect, 1200)
      }
    }
    connect()
    const interval = window.setInterval(() => {
      const t = Date.now()
      if (t - updated > 5500) ws.close()
      setNow(t)
      for (const [k, r] of rows)
        if (Date.parse(r.observed_at) < t - 62000) {
          rows.delete(k)
          changed = true
        }
      if (changed) {
        setReadings([...rows.values()].sort((a, b) => a.observed_at.localeCompare(b.observed_at)))
        changed = false
      }
    }, 250)
    return () => {
      active = false
      clearInterval(interval)
      clearTimeout(timer)
      ws.close()
    }
  }, [])
  return { status, setStatus, readings, connected, now }
}
