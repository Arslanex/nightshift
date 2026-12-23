import { Link } from "react-router";

import { formatDate } from "./format";
import type { Issue } from "./api";

export function IssueSummary({ issue }: { issue: Issue }) {
  return (
    <article>
      <h2>
        <Link to={`/issues/${issue.id}`}>{issue.title}</Link>
      </h2>
      <p className="ui-muted">{formatDate(issue.published_at)}</p>
    </article>
  );
}
