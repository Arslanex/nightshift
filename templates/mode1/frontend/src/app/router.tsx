import { Route, Routes } from "react-router";

import { IssueDetailPage } from "../pages/issue-detail";
import { IssueListPage } from "../pages/issue-list";
import { NotFoundPage } from "../pages/not-found";
import { UnsubscribePage } from "../pages/unsubscribe";
import { Shell } from "./shell/Shell";

// Rota → sayfa. Yerleşimi sayfa değil, bu dosya seçer.
export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Shell layout="tek-sutun" />}>
        <Route path="/" element={<IssueListPage />} />
        <Route path="/issues/:id" element={<IssueDetailPage />} />
        <Route path="/unsubscribe" element={<UnsubscribePage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
