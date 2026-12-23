import { useData } from "../api/use-data";
import { listIssues } from "../features/issues/api";
import { IssueSummary } from "../features/issues/IssueSummary";
import { SubscribeForm } from "../features/subscribers/SubscribeForm";
import { EmptyState, ErrorState, LoadingState, PageHeader } from "../ui";

export function IssueListPage() {
  const issues = useData(listIssues, "issues");

  return (
    <>
      <PageHeader title="Bültenler" lead="Yayınlanan her sayı burada." />
      {issues.status === "loading" && <LoadingState />}
      {issues.status === "error" && <ErrorState message="Bültenler yüklenemedi. Sayfayı yenileyin." />}
      {issues.status === "ready" && issues.data.items.length === 0 && (
        <EmptyState message="Henüz yayınlanmış bülten yok." />
      )}
      {issues.status === "ready" && issues.data.items.map((issue) => <IssueSummary key={issue.id} issue={issue} />)}
      <SubscribeForm />
    </>
  );
}
