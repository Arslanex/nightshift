import { Link, useParams } from "react-router";

import { useData } from "../api/use-data";
import { getIssue } from "../features/issues/api";
import { formatDate } from "../features/issues/format";
import { ErrorState, LoadingState, PageHeader } from "../ui";

const back = <Link to="/">Bültenlere dön</Link>;

export function IssueDetailPage() {
  const { id = "" } = useParams();
  const issue = useData(() => getIssue(id), id);

  if (issue.status === "loading") return <LoadingState />;
  if (issue.status === "error") {
    const missing = issue.error.status === 404;
    return <ErrorState message={missing ? "Bu bülten yok." : "Bülten yüklenemedi. Sayfayı yenileyin."} action={back} />;
  }
  return (
    <article>
      <PageHeader title={issue.data.title} lead={formatDate(issue.data.published_at)} />
      {issue.data.body.split(/\n{2,}/).map((paragraph, index) => (
        <p key={index}>{paragraph}</p>
      ))}
      {back}
    </article>
  );
}
