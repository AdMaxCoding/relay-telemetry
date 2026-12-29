import React, { useRef, useId, useState, useEffect } from 'react'
import { clock, val, Point, metrics } from './telemetry'

type Props = {
  data: Point[]
  metric: string
  start: number
  end: number
  mini?: boolean
  replay?: boolean
}
export function Chart({ data, metric, start, end, mini = false, replay = false }: Props) {
  const root = useRef<HTMLDivElement>(null)
  const [w, width] = useState(340)
  const [pointer, aim] = useState<number | null>(null)
  const gradient = useId().replaceAll(':', '')
  useEffect(() => {
    const obs = new ResizeObserver(([box]) => width(Math.max(1, box.contentRect.width)))
    obs.observe(root.current!)
    return () => obs.disconnect()
  }, [])
  const m = metrics[metric],
    h = mini ? 41 : 242,
    left = mini ? 1 : 47,
    right = mini ? 1 : 12,
    top = mini ? 5 : 12,
    base = mini ? h - 3 : h - 33
  const visible = data.filter((p) => p.x >= start && p.x <= end)
  const flat = visible.map((p) => p.y)
  const low = flat.length ? Math.min(...flat) : 0,
    high = flat.length ? Math.max(...flat) : 1
  const span = Math.max(high - low, Math.abs(high) * 0.035, 1)
  const unit = Math.pow(10, Math.floor(Math.log10(span / 4)))
  const stride = ([1, 2, 2.5, 5, 10].find((i) => i * unit >= span / 4) || 10) * unit
  const bottom = mini
    ? low - Math.max(span - (high - low), 0) / 2
    : Math.max(low >= 0 ? 0 : -Infinity, Math.floor((low - span * 0.13) / stride) * stride)
  const ceiling = mini
    ? bottom + span
    : Math.max(bottom + 4 * stride, Math.ceil((high + span * 0.12) / stride) * stride)
  const X = (time: number) => left + ((time - start) / (end - start)) * (w - left - right)
  const Y = (v: number) => base - ((v - bottom) / (ceiling - bottom)) * (base - top)
  const sections: Point[][] = []
  const factor = Math.max(1, Math.ceil(visible.length / Math.max(1, w * 1.5)))
  for (const p of visible) {
    const prev = sections.at(-1)?.at(-1)
    if (!prev || p.x - prev.x > m.gap) sections.push([])
    sections.at(-1)!.push(p)
  }
  const ticks = Math.round((ceiling - bottom) / stride)
  const n = w >= 560 ? 6 : w >= 350 ? 3 : w >= 255 ? 2 : 1
  const f = (v: number) => (replay ? (v / 1000).toFixed(1) + 's' : clock(v))
  const nearest =
    pointer === null
      ? undefined
      : visible.reduce<Point | undefined>(
          (a, p) => (!a || Math.abs(X(p.x) - pointer) < Math.abs(X(a.x) - pointer) ? p : a),
          undefined,
        )
  const spot =
    nearest &&
    Math.abs(X(nearest.x) - pointer!) < Math.max(18, ((w - right - left) * m.gap) / (end - start))
      ? nearest
      : null
  return (
    <div ref={root} className={mini ? 'mini' : 'plot'}>
      <svg
        width="100%"
        height={h}
        role="img"
        aria-label={m.name + ' in ' + m.unit}
        onPointerMove={
          mini ? undefined : (e) => aim(e.clientX - e.currentTarget.getBoundingClientRect().left)
        }
        onPointerLeave={() => aim(null)}
      >
        <defs>
          <linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor={m.color} stopOpacity={mini ? 0.17 : 0.2} />
            <stop offset="100%" stopColor={m.color} stopOpacity=".01" />
          </linearGradient>
        </defs>
        {!mini &&
          Array.from({ length: ticks + 1 }, (_, i) => {
            const v = bottom + i * stride
            return (
              <g key={i}>
                <text x={left - 11} y={Y(v) + 4} textAnchor="end">
                  {Math.abs(v) >= 10000 ? (v / 1000).toFixed(1) + 'k' : Number(v.toFixed(2))}
                </text>
                <line
                  x1={left}
                  x2={w - right}
                  y1={Y(v)}
                  y2={Y(v)}
                  stroke="#e6e9ef"
                  strokeDasharray={i ? '3 4' : ''}
                />
              </g>
            )
          })}
        {!mini &&
          Array.from({ length: n + 1 }, (_, i) => {
            const t = start + ((end - start) * i) / n
            return (
              <text key={i} x={X(t)} y={h - 7} textAnchor={!i ? 'start' : i === n ? 'end' : 'middle'}>
                {f(t)}
              </text>
            )
          })}
        {sections.map((part, index) => {
          const first = part[0],
            last = part.at(-1)!
          const d = part
            .filter((_, i) => i % factor === 0 || i === part.length - 1)
            .map((p, i) => (i ? 'L' : 'M') + X(p.x).toFixed(1) + ' ' + Y(p.y).toFixed(1))
            .join(' ')
          return (
            <g key={index}>
              <path
                d={d + ' L ' + X(last.x) + ' ' + base + ' L ' + X(first.x) + ' ' + base + ' Z'}
                fill={'url(#' + gradient + ')'}
              />
              <path
                d={d}
                stroke={m.color}
                strokeWidth={mini ? 1.8 : 2.35}
                strokeLinejoin="round"
                strokeLinecap="round"
                fill="none"
              />
              {(!mini || part.length === 1) && (
                <circle cx={X(last.x)} cy={Y(last.y)} r={mini ? 1.5 : 3.7} fill={m.color} />
              )}
            </g>
          )
        })}
        {spot && (
          <g>
            <line
              x1={X(spot.x)}
              x2={X(spot.x)}
              y1={top}
              y2={base}
              stroke="#7c8795"
              strokeDasharray="4 3"
            />
            <circle cx={X(spot.x)} cy={Y(spot.y)} r={5} stroke="white" strokeWidth={2} fill={m.color} />
          </g>
        )}
      </svg>
      {!mini && !visible.length && <div className="plot-empty">No readings in this window</div>}
      {spot && (
        <div className="tooltip" style={{ left: Math.max(0, Math.min(X(spot.x) - 62, w - 135)) }}>
          {f(spot.x)}
          <br />
          <b>
            {val(spot.y, m.digits)} {m.unit}
          </b>
        </div>
      )}
    </div>
  )
}
