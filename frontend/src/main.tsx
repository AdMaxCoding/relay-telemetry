import { useState, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowRight,
  ArrowDownToLine,
  CheckCircle2,
  ChevronDown,
  Cpu,
  Database,
  FileClock,
  History as Past,
  Layers3,
  LayoutDashboard,
  Play,
  Radio,
  RotateCcw,
  Server,
  SlidersHorizontal,
  Square,
  TimerReset,
  TriangleAlert,
  Unplug,
  X,
  CarFront,
  Thermometer,
  WifiOff,
} from 'lucide-react'
import { api, sources, metrics, val, clock, points, useTelemetry, dateTime } from './telemetry'
import type { Source, Controls, Status, Reading, Capture, Incident, Trace } from './telemetry'
import { Chart } from './Chart'
import './style.css'

const tabs = ['Overview', 'History', 'Incidents', 'Replay'] as const
type Tab = (typeof tabs)[number]
const icons = [LayoutDashboard, Past, TriangleAlert, TimerReset]
const sourceIcons = { 'vehicle-01': CarFront, 'host-01': Cpu, 'server-01': Server }
const sourceName = (id: string) => sources[id as Source]?.name || id
const timeSpan = (ms: number) =>
  ms > 60000
    ? Math.floor(ms / 60000) + 'm ' + Math.floor((ms % 60000) / 1000) + 's'
    : (ms / 1000).toFixed(1) + 's'
const controlItems = [
  { key: 'loss', title: 'Drop speed signal', hint: 'Pause one sensor', icon: Radio },
  { key: 'heat', title: 'Overheat motor', hint: 'Raise temperature above 90°C', icon: Thermometer },
  { key: 'pause', title: 'Pause uploads', hint: 'Buffer readings locally', icon: Unplug },
] as const

function Picker({ source, choose }: { source: Source; choose: (s: Source) => void }) {
  const Icon = sourceIcons[source]
  return (
    <label className="picker">
      <Icon size={17} />
      {sourceName(source)}
      <ChevronDown size={15} />
      <select
        aria-label="Telemetry source"
        value={source}
        onChange={(e) => choose(e.target.value as Source)}
      >
        {Object.entries(sources).map(([key, s]) => (
          <option key={key} value={key}>
            {s.name}
          </option>
        ))}
      </select>
    </label>
  )
}
function Choice({
  label,
  options,
  value,
  change,
}: {
  label: string
  options: string[][]
  value: string
  change: (v: string) => void
}) {
  return (
    <label className="picker choice">
      {options.find(([k]) => k === value)?.[1]}
      <ChevronDown size={15} />
      <select value={value} aria-label={label} onChange={(e) => change(e.target.value)}>
        {options.map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </select>
    </label>
  )
}
function Panel({
  status,
  update,
  disabled,
}: {
  status: Status
  update: (c: Partial<Controls>) => void
  disabled: boolean
}) {
  const ctl = status.controls
  const dirty = ctl.heat || ctl.loss || ctl.pause || ctl.profile !== 'city'
  return (
    <section className="card simulation">
      <div className="row">
        <h2>
          <SlidersHorizontal />
          Simulation
        </h2>
        <button
          className="quiet"
          disabled={!dirty || disabled}
          onClick={() => update({ loss: false, heat: false, pause: false, profile: 'city' })}
        >
          <RotateCcw size={13} />
          Reset
        </button>
      </div>
      <div className="profile">
        <span className="label">Drive profile</span>
        <Choice
          label="Drive profile"
          value={ctl.profile}
          change={(profile) => update({ profile })}
          options={[
            ['city', 'City drive'],
            ['highway', 'Highway'],
            ['parked', 'Parked'],
          ]}
        />
      </div>
      {controlItems.map(({ key, icon: Icon, title, hint }) => (
        <button
          role="switch"
          key={key}
          aria-checked={ctl[key]}
          aria-label={title}
          className="switch"
          disabled={disabled}
          onClick={() => update({ [key]: !ctl[key] })}
        >
          <Icon size={18} />
          <span>
            <b>{title}</b>
            <small>{hint}</small>
          </span>
          <i />
        </button>
      ))}
    </section>
  )
}
function IncidentList({
  list,
  now,
  run,
  open,
  full = false,
}: {
  list: Incident[]
  now: number
  run: string
  open: (x: Incident) => void
  full?: boolean
}) {
  if (!list.length)
    return (
      <div className="empty">
        <CheckCircle2 size={23} />
        <div>
          <b>No incidents to display</b>
          <small>
            {full
              ? 'New signal and temperature alerts will appear here.'
              : 'Try dropping the speed signal in Simulation.'}
          </small>
        </div>
      </div>
    )
  return (
    <div className="events">
      {list.map((i) => {
        const lost = i.rule === 'speed_stale',
          active = !i.ended_at && i.run_id === run
        return (
          <button key={i.id} className="event" onClick={() => open(i)}>
            <span className={'event-icon ' + (active ? 'warn' : '')}>
              {lost ? <Radio size={17} /> : <Thermometer size={17} />}
            </span>
            <span>
              <b>{lost ? 'Speed signal lost' : 'Motor temperature high'}</b>
              <small>
                {sourceName(i.source_id)} · {dateTime(Date.parse(i.started_at))}
              </small>
            </span>
            <span className="duration">
              {i.ended_at || active
                ? timeSpan((i.ended_at ? Date.parse(i.ended_at) : now) - Date.parse(i.started_at))
                : '–'}
            </span>
            <span className={'pill ' + (active ? 'warn' : '')}>
              {active ? 'Active' : i.ended_at ? 'Resolved' : 'Interrupted'}
            </span>
            <ArrowRight size={15} />
          </button>
        )
      })}
    </div>
  )
}
function Pipeline({ s }: { s: Status }) {
  return (
    <section className="card pipeline">
      <div className="row">
        <h2>
          <Layers3 />
          Data pipeline
        </h2>
        <span className="tag">{s.database}</span>
      </div>
      <div className="stats">
        <div>
          <small>Ingest rate</small>
          <b>
            {val(s.rate, 1)} <em>/s</em>
          </b>
        </div>
        <div>
          <small>Stored</small>
          <b>{val(s.total)}</b>
        </div>
        <div>
          <small>Queued</small>
          <b className={s.queued > 50 ? 'orange' : ''}>{val(s.queued)}</b>
        </div>
      </div>
      <div className="foot">
        {s.bus || 'Direct'} · {val(s.invalid || 0)} invalid · {val(s.dropped || 0)} dropped ·{' '}
        {val(s.quarantined || 0)} quarantined
      </div>
    </section>
  )
}

function CardRow({
  source,
  metric,
  show,
  readings,
  now,
  live,
}: {
  source: Source
  metric: string
  show: (m: string) => void
  readings: Reading[]
  now: number
  live: boolean
}) {
  return (
    <div className="tiles">
      {sources[source].metrics.slice(0, 4).map((k) => {
        const m = metrics[k],
          Icon = m.icon,
          data = points(readings, k, source),
          p = data.at(-1)
        const current = p && live && now - p.x < Math.max(m.gap, 750)
        return (
          <button
            className={'tile card'}
            key={k}
            aria-pressed={metric === k}
            onClick={() => show(k)}
            style={{ '--tone': m.color } as React.CSSProperties}
          >
            <span className="tile-label">
              <Icon size={17} />
              {m.name}
            </span>
            <div className="tile-main">
              <div className="number">
                {current ? val(p.y, m.digits) : '–'} <span>{m.unit}</span>
              </div>
              <Chart
                data={data}
                metric={k}
                mini
                start={Math.max(now - 18000, Math.min(data[0]?.x || 0, now - 3500))}
                end={now}
              />
            </div>
            <small>
              {current ? 'Latest · ' + clock(p.x) : p ? 'Last seen ' + clock(p.x) : 'Waiting for data'}
            </small>
          </button>
        )
      })}
    </div>
  )
}
function LiveChart({
  data,
  metric,
  source,
  show,
  now,
}: {
  data: Reading[]
  metric: string
  source: Source
  show: (m: string) => void
  now: number
}) {
  const [seconds, period] = useState(30)
  const m = metrics[metric]
  const samples = points(data, metric, source)
  const start = Math.max(now - seconds * 1000, Math.min(samples[0]?.x || 0, now - 6000))
  const series = samples.filter((p) => p.x >= start && p.x <= now)
  const values = series.map((p) => p.y)
  return (
    <section className="card main-chart">
      <div className="row wrap">
        <div className="chart-select">
          <span style={{ background: m.color }} />
          <Choice
            label="Chart metric"
            options={sources[source].metrics.map((k) => [k, metrics[k].name])}
            value={metric}
            change={show}
          />
          <small>{m.unit}</small>
        </div>
        <div className="segments">
          {[15, 30, 60].map((s) => (
            <button key={s} onClick={() => period(s)} aria-pressed={seconds === s}>
              {s}s
            </button>
          ))}
        </div>
      </div>
      <Chart data={series} metric={metric} start={start} end={now} />
      <div className="summary">
        <span>
          Min <b>{values.length ? val(Math.min(...values), m.digits) : '–'}</b>
        </span>
        <span>
          Avg{' '}
          <b>{values.length ? val(values.reduce((s, x) => s + x, 0) / values.length, m.digits) : '–'}</b>
        </span>
        <span>
          Max <b>{values.length ? val(Math.max(...values), m.digits) : '–'}</b>
        </span>
        <span>{values.length} samples</span>
      </div>
    </section>
  )
}

function App() {
  const [tab, setTab] = useState<Tab>('Overview')
  const [source, setSource] = useState<Source>('vehicle-01')
  const [metric, show] = useState<string>('speed_kmh')
  const [detail, inspect] = useState<Incident>()
  const [capture, selectCapture] = useState('example')
  const [error, fail] = useState('')
  const [filter, setFilter] = useState('all')
  const { status: s, setStatus, readings, connected, now } = useTelemetry()
  const nActive = s?.incidents.filter((i) => !i.ended_at && i.run_id === s.run).length || 0
  const live = connected && s?.online
  const go = (t: Tab) => {
    inspect(undefined)
    setTab(t)
    fail('')
    setFilter('all')
  }
  const choose = (key: Source) => {
    setSource(key)
    show(sources[key].metrics[0])
    inspect(undefined)
  }
  function open(i: Incident) {
    go('History')
    choose('vehicle-01')
    show(i.rule === 'overheat' ? 'temp_c' : 'speed_kmh')
    inspect(i)
  }
  async function update(delta: Partial<Controls>) {
    try {
      setStatus(await api<Status>('control', delta))
      fail('')
    } catch (e) {
      fail(String(e))
    }
  }
  async function record() {
    const start = !s?.controls.record
    try {
      const rec = await api<{ id: string }>('recordings', { active: start })
      setStatus(await api<Status>('status'))
      if (!start) {
        selectCapture(rec.id || 'example')
        go('Replay')
      } else go('Overview')
    } catch (e) {
      fail(String(e))
    }
  }
  return (
    <>
      <header>
        <div className="bar">
          <button className="brand" onClick={() => go('Overview')} aria-label="Relay home">
            <svg width="32" height="32" viewBox="0 0 32 32" aria-hidden>
              <rect width="32" height="32" rx="9" fill="#f25823" />
              <path
                d="M5 17h5l3-8 5 15 3-9h6"
                stroke="#fff"
                strokeWidth="2.6"
                strokeLinecap="round"
                strokeLinejoin="round"
                fill="none"
              />
            </svg>
            Relay
          </button>
          <nav>
            {tabs.map((t, i) => {
              const Icon = icons[i]
              return (
                <button key={t} aria-current={t === tab ? 'page' : undefined} onClick={() => go(t)}>
                  <Icon size={16} />
                  {t}
                  {t === 'Incidents' && nActive > 0 ? <span>{nActive}</span> : null}
                </button>
              )
            })}
          </nav>
          <div className="connection">
            <span className={'dot ' + (live ? 'ok' : 'off')} />
            {live ? 'Collector online' : connected ? 'Collector offline' : 'Connecting…'}
            <time>{clock(now)}</time>
          </div>
        </div>
      </header>
      <main>
        <div className="heading">
          <h1>{tab === 'Overview' ? 'Live telemetry' : tab}</h1>
          <div className="actions">
            {(tab === 'Overview' || tab === 'History') && <Picker source={source} choose={choose} />}
            {(tab === 'Overview' || tab === 'Replay' || s?.controls.record) && (
              <button
                className={'primary ' + (s?.controls.record ? 'recording' : '')}
                disabled={!live}
                onClick={record}
                title="Record raw vehicle CAN frames"
              >
                {s?.controls.record ? <Square size={13} fill="currentColor" /> : <i />}
                {s?.controls.record ? 'Stop recording' : 'Record drive'}
              </button>
            )}
          </div>
        </div>
        {error && (
          <div className="notice" role="alert">
            {error}
            <button onClick={() => fail('')}>
              <X size={16} />
            </button>
          </div>
        )}
        {!connected && s && (
          <div className="notice">
            <WifiOff size={16} />
            Connection interrupted. Reconnecting…
          </div>
        )}
        {connected && s && !s.online && (
          <div className="notice">No collector heartbeat. The last readings may be stale.</div>
        )}
        {s?.controls.pause && (
          <div className="notice">
            <Unplug size={16} />
            Uploads paused · {s.queued} records waiting locally
            <button onClick={() => update({ pause: false })}>Resume uploads</button>
          </div>
        )}
        {s?.controls.record && (
          <div className="record-banner">Recording vehicle frames · Maximum 10 minutes</div>
        )}
        {!s ? (
          <div className="card empty">Connecting to the telemetry service…</div>
        ) : (
          <>
            {tab === 'Overview' && (
              <>
                <CardRow
                  {...{ source, metric, show, readings, now }}
                  live={!!live && !s.controls.pause}
                />
                <div className="layout">
                  <LiveChart {...{ source, metric, show, now }} data={readings} />
                  <Panel status={s} update={update} disabled={!live} />
                  <section className="card incident-card">
                    <div className="row">
                      <h2>
                        <TriangleAlert />
                        Recent incidents
                      </h2>
                      <button className="quiet" onClick={() => go('Incidents')}>
                        View all <ArrowRight size={14} />
                      </button>
                    </div>
                    <IncidentList list={s.incidents.slice(0, 3)} now={now} run={s.run} open={open} />
                  </section>
                  <Pipeline s={s} />
                </div>
                <footer>
                  <span>
                    Relay 1.0 ·{' '}
                    {source === 'vehicle-01'
                      ? 'Simulated CAN frames'
                      : source === 'host-01'
                        ? 'Host system readings'
                        : s.external
                          ? 'External HTTP service'
                          : 'Relay API measurements'}
                  </span>
                  <a href="/docs" target="_blank" rel="noreferrer">
                    API documentation ↗
                  </a>
                </footer>
              </>
            )}
            {tab === 'History' && (
              <HistoryView key={detail?.id || source} {...{ source, metric, show, detail }} />
            )}
            {tab === 'Incidents' && (
              <section className="card">
                <div className="row wrap">
                  <h2>
                    <TriangleAlert />
                    Incident log
                  </h2>
                  <Choice
                    label="Incident status"
                    value={filter}
                    change={setFilter}
                    options={['all', 'active', 'resolved', 'interrupted'].map((f) => [
                      f,
                      f[0].toUpperCase() + f.slice(1),
                    ])}
                  />
                </div>
                <p className="hint">
                  Select an incident to inspect the signal around the time of detection. Showing up to
                  200 recent incidents.
                </p>
                <IncidentList
                  full
                  list={s.incidents.filter(
                    (i) =>
                      filter === 'all' ||
                      (i.ended_at ? 'resolved' : i.run_id === s.run ? 'active' : 'interrupted') ===
                        filter,
                  )}
                  now={now}
                  run={s.run}
                  open={open}
                />
              </section>
            )}
            {tab === 'Replay' && (
              <Replay selected={capture} choose={selectCapture} active={s.controls.record} />
            )}
          </>
        )}
      </main>
    </>
  )
}

function HistoryView({
  source,
  metric,
  show,
  detail,
}: {
  source: Source
  metric: string
  show: (k: string) => void
  detail?: Incident
}) {
  const initial = detail ? Date.parse(detail.started_at) + 15000 : Date.now()
  const [end, setEnd] = useState(initial)
  const [span, setSpan] = useState(detail ? '30' : '60')
  const [data, setData] = useState<Reading[]>([])
  const [error, fail] = useState('')
  const [page, setPage] = useState(0)
  const start = end - Number(span) * 1000
  const uri =
    'history?' +
    new URLSearchParams({
      source,
      metric,
      start: new Date(start).toISOString(),
      end: new Date(end).toISOString(),
      limit: '50000',
    })
  const m = metrics[metric]
  useEffect(() => {
    let alive = true
    setPage(0)
    setData([])
    fail('')
    api<Reading[]>(uri)
      .then((res) => {
        if (alive) setData(res)
      })
      .catch((e) => {
        if (alive) fail(String(e))
      })
    return () => {
      alive = false
    }
  }, [uri])
  const local = new Date(end - new Date(end).getTimezoneOffset() * 60000).toISOString().slice(0, 19)
  const rows = data
    .slice()
    .reverse()
    .slice(page * 10, (page + 1) * 10)
  return (
    <>
      <section className="card history">
        <div className="toolbar">
          <Choice
            label="History metric"
            value={metric}
            options={sources[source].metrics.map((k) => [k, metrics[k].name])}
            change={show}
          />
          <Choice
            label="History duration"
            value={span}
            change={setSpan}
            options={[
              ['30', '30 seconds'],
              ['60', '1 minute'],
              ['300', '5 minutes'],
              ['900', '15 minutes'],
              ['3600', '1 hour'],
            ]}
          />
          <label>
            Ending{' '}
            <input
              type="datetime-local"
              step={1}
              value={local}
              onChange={(e) => {
                if (e.target.value) setEnd(new Date(e.target.value).getTime())
              }}
            />
          </label>
          <button className="secondary" onClick={() => setEnd(Date.now())}>
            Now
          </button>
          <a className="primary" href={'/v1/' + uri + '&format=csv'} download>
            <ArrowDownToLine size={16} />
            CSV
          </a>
        </div>
        {error && <div className="notice">{error}</div>}
        {detail && (
          <p className="hint">
            Incident detected at {dateTime(Date.parse(detail.started_at))}. A blank interval indicates no
            stored measurements.
          </p>
        )}
        <div className="row">
          <h2>
            {m.name} <small>{m.unit}</small>
          </h2>
          <span className="tag">{val(data.length)} readings</span>
        </div>
        <Chart data={points(data, metric, source)} {...{ start, end, metric }} />
      </section>
      <section className="card">
        <div className="row wrap">
          <h2>
            <Database />
            Measurements
          </h2>
          <div className="row paging">
            <button className="quiet" disabled={!page} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            <small>
              {page + 1} / {Math.max(1, Math.ceil(data.length / 10))}
            </small>
            <button
              className="quiet"
              disabled={(page + 1) * 10 >= data.length}
              onClick={() => setPage(page + 1)}
            >
              Next
            </button>
          </div>
        </div>
        <div className="scroller">
          <table>
            <thead>
              <tr>
                <th>Observed locally</th>
                <th>Sequence</th>
                <th>Value</th>
                <th>Time to API</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.run_id + r.seq}>
                  <td>
                    {dateTime(Date.parse(r.observed_at))}.{r.observed_at.slice(20, 23)}
                  </td>
                  <td>#{r.seq}</td>
                  <td>
                    {val(r.value, m.digits)} {m.unit}
                  </td>
                  <td>{Date.parse(r.received_at) - Date.parse(r.observed_at)} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  )
}

function Replay({
  selected,
  choose,
  active,
}: {
  selected: string
  choose: (v: string) => void
  active: string | null
}) {
  const [choices, list] = useState<Capture[]>([])
  const [timeout, setTimeoutMs] = useState('1000')
  const [data, load] = useState<{ baseline: Trace; candidate: Trace }>()
  const [err, fail] = useState('')
  const [iteration, again] = useState(0)
  useEffect(() => {
    let alive = true
    load(undefined)
    fail('')
    Promise.all([
      api<Capture[]>('recordings'),
      api<{ baseline: Trace; candidate: Trace }>('recordings/' + selected + '?timeout=' + timeout),
    ])
      .then(([c, d]) => {
        if (alive) {
          list(c)
          load(d)
        }
      })
      .catch((e) => {
        if (alive) fail(String(e))
      })
    return () => {
      alive = false
    }
  }, [selected, timeout, iteration, active])
  const base = data?.baseline
  const firstChange =
    data &&
    (() => {
      const a = data.baseline.events,
        b = data.candidate.events
      for (let i = 0; i < Math.max(a.length, b.length); i++) {
        if (JSON.stringify(a[i]) !== JSON.stringify(b[i]))
          return Math.min(a[i]?.ms ?? Infinity, b[i]?.ms ?? Infinity)
      }
    })()
  return (
    <>
      <section className="card history">
        <div className="row wrap">
          <h2>
            <FileClock />
            Recorded inputs
          </h2>
          <div className="row wrap">
            <a className="quiet" href={'/v1/recordings/' + selected + '?format=html'} download>
              <ArrowDownToLine size={16} />
              Offline report
            </a>
            <a className="quiet" href={'/v1/recordings/' + selected + '?format=csv'} download>
              <ArrowDownToLine size={16} />
              Raw frames
            </a>
          </div>
        </div>
        <p className="hint">
          Compare two speed timeouts on the same raw CAN frames. Replay runs in isolation and leaves live
          history unchanged.
        </p>
        <div className="toolbar">
          <Choice
            label="Recording"
            value={selected}
            change={choose}
            options={choices.map((c) => [
              c.id,
              c.id === 'example'
                ? 'Example · 5s signal loss'
                : dateTime(c.created) + ' · ' + timeSpan(c.duration),
            ])}
          />
          <Choice
            label="Comparison timeout"
            value={timeout}
            change={setTimeoutMs}
            options={['250', '750', '1000', '2000', '6000'].map((t) => [t, t + ' ms timeout'])}
          />
          <button className="primary" onClick={() => again(iteration + 1)}>
            <Play size={14} />
            Run again
          </button>
        </div>
        {err && <div className="notice">{err}</div>}
        {base && (
          <>
            <div className="row">
              <h2>
                Vehicle speed <small>km/h</small>
              </h2>
              <span className="tag">{base.speeds.length} readings</span>
            </div>
            <Chart
              data={base.speeds.map(([x, y]) => ({ x, y }))}
              metric="speed_kmh"
              start={0}
              end={Math.max(1, base.duration)}
              replay
            />
            <p className="hint">
              {firstChange == null
                ? 'Both detectors made the same decisions.'
                : 'First different decision at ' + (firstChange / 1000).toFixed(2) + 's.'}{' '}
              {selected === 'example' &&
                'The example should open at 2.50s and clear at 7.10s with a 500 ms timeout.'}
            </p>
          </>
        )}
      </section>
      {data && (
        <div className="compare">
          {[data.baseline, data.candidate].map((d, i) => (
            <div className="card" key={i}>
              <div className="row wrap">
                <h2>{i ? 'Comparison' : 'Baseline'}</h2>
                <span className="tag">{d.timeout} ms timeout</span>
              </div>
              {!d.events.length ? (
                <div className="empty">No transitions detected</div>
              ) : (
                d.events.map((e, j) => (
                  <div key={j} className="row change">
                    <span>{(e.ms / 1000).toFixed(2)}s</span>
                    <b>{e.title}</b>
                    <span className={'pill ' + (e.opened ? 'warn' : '')}>
                      {e.opened ? 'Opened' : 'Cleared'}
                    </span>
                  </div>
                ))
              )}
            </div>
          ))}
        </div>
      )}
    </>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
