import { api, type Schemas } from "../../api/client";

export type Issue = Schemas["IssueOut"];

export const listIssues = () => api<Schemas["IssueListOut"]>("/issues");
export const getIssue = (id: string) => api<Issue>(`/issues/${encodeURIComponent(id)}`);
