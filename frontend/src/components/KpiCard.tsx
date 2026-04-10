export function KpiCard({
  label,
  value,
  sub,
}: {
  label: string;
  value: string;
  sub?: string;
}) {
  return (
    <div className="card flex flex-col gap-2">
      <div className="text-xs uppercase tracking-wider text-text-muted">{label}</div>
      <div className="text-kpi font-display text-text">{value}</div>
      {sub && <div className="text-sm text-text-muted">{sub}</div>}
    </div>
  );
}
