import { Table2, BarChart3 } from "lucide-react";
import { useState, type ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatCompactMoney, formatDate, formatMoney } from "../utils/format";
import { Card, cx } from "./ui";

// Validated categorical order (see dataviz reference palette). Colour follows the entity, never rank.
export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const GRID = "#e7e7e7";
const AXIS = "#c2c2c2";
const TICK = { fill: "#666666", fontSize: 12 };

export function ChartCard({ title, subtitle, table, children, className }: {
  title: string;
  subtitle?: ReactNode;
  table: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  const [showTable, setShowTable] = useState(false);
  return (
    <Card
      className={className}
      title={
        <span>
          {title}
          {subtitle && <span className="block text-xs font-normal text-muted">{subtitle}</span>}
        </span>
      }
      actions={
        <button
          type="button"
          onClick={() => setShowTable(!showTable)}
          className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs text-muted hover:bg-canvas hover:text-ink"
          aria-pressed={showTable}
        >
          {showTable ? <BarChart3 className="size-3.5" aria-hidden /> : <Table2 className="size-3.5" aria-hidden />}
          {showTable ? "גרף" : "טבלה"}
        </button>
      }
    >
      {showTable ? <div className="max-h-80 overflow-auto">{table}</div> : children}
    </Card>
  );
}

function TooltipBox({ title, rows }: { title: ReactNode; rows: { label: string; value: string; color?: string }[] }) {
  return (
    <div dir="rtl" className="min-w-40 rounded-md border border-line bg-surface px-3 py-2 text-xs shadow-lg">
      <p className="mb-1 font-medium text-ink">{title}</p>
      {rows.map((row) => (
        <p key={row.label} className="flex items-center justify-between gap-4 text-muted">
          <span className="flex items-center gap-1.5">
            {row.color && <span className="inline-block size-2 rounded-full" style={{ background: row.color }} />}
            {row.label}
          </span>
          <span className="font-medium text-ink tabular">{row.value}</span>
        </p>
      ))}
    </div>
  );
}

export interface RankedRow {
  label: string;
  value: number;
  detail: string;
}

/** Ranked horizontal bars (RTL: labels on the right, bars grow leftwards). Single series = one colour. */
export function RankedBars({ rows, valueLabel }: { rows: RankedRow[]; valueLabel: string }) {
  const height = Math.max(140, rows.length * 38 + 30);
  return (
    <div dir="ltr" style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 8, bottom: 4, left: 8 }} barCategoryGap={8}>
          <CartesianGrid horizontal={false} stroke={GRID} />
          <XAxis type="number" reversed tickFormatter={formatCompactMoney} tick={TICK} axisLine={{ stroke: AXIS }} tickLine={false} />
          <YAxis
            type="category"
            dataKey="label"
            orientation="right"
            width={170}
            tick={{ ...TICK, fill: "#17212b" }}
            axisLine={{ stroke: AXIS }}
            tickLine={false}
            interval={0}
          />
          <Tooltip
            cursor={{ fill: "rgba(31,58,77,0.06)" }}
            content={({ active, payload }) => {
              const row = payload?.[0]?.payload as RankedRow | undefined;
              if (!active || !row) return null;
              return <TooltipBox title={row.label} rows={[{ label: valueLabel, value: formatMoney(row.value) }, { label: "מסמכים", value: row.detail }]} />;
            }}
          />
          <Bar dataKey="value" fill={SERIES[0]} radius={[4, 0, 0, 4]} maxBarSize={22} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export interface MonthPoint {
  month: string;
  label: string;
  spend: number;
  invoices: number;
  deliveryNotes: number;
}

export function MonthlyBars({ data }: { data: MonthPoint[] }) {
  return (
    <div dir="ltr" className="h-64">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 8 }}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="label" tick={TICK} axisLine={{ stroke: AXIS }} tickLine={false} />
          <YAxis tickFormatter={formatCompactMoney} tick={TICK} axisLine={false} tickLine={false} width={56} />
          <Tooltip
            cursor={{ fill: "rgba(31,58,77,0.06)" }}
            content={({ active, payload }) => {
              const row = payload?.[0]?.payload as MonthPoint | undefined;
              if (!active || !row) return null;
              return (
                <TooltipBox
                  title={row.label}
                  rows={[
                    { label: "הוצאה (חשבוניות)", value: formatMoney(row.spend) },
                    { label: "חשבוניות", value: String(row.invoices) },
                    { label: "תעודות משלוח", value: String(row.deliveryNotes) },
                  ]}
                />
              );
            }}
          />
          <Bar dataKey="spend" fill={SERIES[0]} radius={[4, 4, 0, 0]} maxBarSize={44} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export interface PriceRow {
  date: string;
  [series: string]: string | number | null;
}

export function PriceLines({ data, series, unit }: { data: PriceRow[]; series: string[]; unit: string }) {
  return (
    <div dir="ltr" className="h-72">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="date" tickFormatter={(value: string) => formatDate(value)} tick={TICK} axisLine={{ stroke: AXIS }} tickLine={false} />
          <YAxis
            tick={TICK}
            axisLine={false}
            tickLine={false}
            width={64}
            domain={["auto", "auto"]}
            tickFormatter={(value: number) => `₪${value.toFixed(2)}`}
          />
          <Tooltip
            cursor={{ stroke: AXIS, strokeWidth: 1 }}
            content={({ active, payload, label }) => {
              if (!active || !payload?.length) return null;
              return (
                <TooltipBox
                  title={formatDate(String(label))}
                  rows={payload
                    .filter((p) => p.value !== null && p.value !== undefined)
                    .map((p) => ({ label: String(p.name), value: `${formatMoney(Number(p.value))} / ${unit}`, color: String(p.color) }))}
                />
              );
            }}
          />
          {series.length > 1 && <Legend wrapperStyle={{ fontSize: 12, direction: "rtl" }} />}
          {series.map((name, index) => (
            <Line
              key={name}
              type="linear"
              dataKey={name}
              name={name}
              stroke={SERIES[index % SERIES.length]}
              strokeWidth={2}
              dot={{ r: 4, strokeWidth: 2, stroke: "#ffffff", fill: SERIES[index % SERIES.length] }}
              activeDot={{ r: 6 }}
              connectNulls
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function DataTable({ columns, rows }: { columns: { key: string; label: string; numeric?: boolean }[]; rows: Record<string, ReactNode>[] }) {
  return (
    <table className="w-full text-sm">
      <thead className="sticky top-0 bg-canvas text-xs text-muted">
        <tr>
          {columns.map((c) => (
            <th key={c.key} className={cx("px-3 py-2 font-medium", c.numeric ? "text-left" : "text-right")}>{c.label}</th>
          ))}
        </tr>
      </thead>
      <tbody className="divide-y divide-line">
        {rows.map((row, i) => (
          <tr key={i}>
            {columns.map((c) => (
              <td key={c.key} className={cx("px-3 py-1.5", c.numeric ? "text-left tabular" : "text-right")}>{row[c.key]}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
