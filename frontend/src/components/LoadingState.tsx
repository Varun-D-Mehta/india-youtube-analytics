export function LoadingState({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="card flex items-center justify-center py-12">
      <div className="text-text-muted text-sm">{label}</div>
    </div>
  );
}
