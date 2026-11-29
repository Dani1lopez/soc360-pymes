import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { TrendDatum } from "../lib/dashboard-metrics";

type TrendChartProps = {
  data: TrendDatum[];
  totals: { opened: number; closed: number };
};

/**
 * Hallazgos detectados (nuevos) y cerrados por día en 30 días. No es el total
 * abierto: ese lo da el gráfico por severidad. El resumen textual hace el
 * gráfico legible; sin movimiento no se dibujan ejes vacíos.
 */
export function TrendChart({ data, totals }: TrendChartProps) {
  return (
    <figure className="space-y-3 rounded-lg border border-border bg-card p-6">
      <figcaption className="space-y-0.5">
        <span className="block text-sm font-medium">Hallazgos detectados y cerrados por día</span>
        <span className="block text-xs text-muted-foreground">
          Últimos 30 días. Los detectados son hallazgos nuevos, no el total abierto.
        </span>
      </figcaption>
      {totals.opened === 0 && totals.closed === 0 ? (
        <p className="flex h-64 items-center justify-center text-center text-sm text-muted-foreground">
          Ningún hallazgo detectado ni cerrado en los últimos 30 días.
        </p>
      ) : (
        <div
          role="img"
          aria-label={`Últimos 30 días: ${totals.opened} hallazgos detectados y ${totals.closed} cerrados.`}
          className="h-64"
        >
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke="var(--border)" strokeOpacity={0.6} />
              <XAxis
                dataKey="label"
                interval={4}
                tick={{
                  fontSize: 11,
                  fill: "var(--muted-foreground)",
                  fontFamily: "var(--font-mono)",
                }}
                axisLine={false}
                tickLine={false}
              />
              <YAxis
                allowDecimals={false}
                width={32}
                tick={{
                  fontSize: 11,
                  fill: "var(--muted-foreground)",
                  fontFamily: "var(--font-mono)",
                }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "var(--card)",
                  border: "1px solid var(--border)",
                  borderRadius: 6,
                  color: "var(--card-foreground)",
                  fontFamily: "var(--font-mono)",
                  fontSize: 12,
                }}
              />
              <Area
                type="monotone"
                dataKey="opened"
                name="Detectados"
                stroke="var(--sev-high)"
                strokeWidth={1.75}
                fill="var(--sev-high)"
                fillOpacity={0.12}
                dot={false}
              />
              <Area
                type="monotone"
                dataKey="closed"
                name="Cerrados"
                stroke="var(--sev-ok)"
                strokeWidth={1.75}
                fill="var(--sev-ok)"
                fillOpacity={0.12}
                dot={false}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
      <p className="font-mono text-[11px] text-muted-foreground tabular-nums">
        Detectados: {totals.opened} · Cerrados: {totals.closed}
      </p>
    </figure>
  );
}
