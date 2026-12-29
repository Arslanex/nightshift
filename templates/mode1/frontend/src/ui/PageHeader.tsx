export function PageHeader({ title, lead }: { title: string; lead?: string }) {
  return (
    <header className="ui-page-header">
      <h1>{title}</h1>
      {lead && <p className="ui-muted">{lead}</p>}
    </header>
  );
}
