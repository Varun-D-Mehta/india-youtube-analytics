export function EmptyState({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="card flex flex-col items-center justify-center py-16 text-center">
      <div className="text-4xl mb-4 text-text-dim">∅</div>
      <h3 className="text-lg font-display text-text mb-2">{title}</h3>
      <p className="text-sm text-text-muted max-w-md">{description}</p>
    </div>
  );
}
