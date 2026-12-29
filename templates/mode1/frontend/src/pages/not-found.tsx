import { Link } from "react-router";

import { EmptyState, PageHeader } from "../ui";

export function NotFoundPage() {
  return (
    <>
      <PageHeader title="Sayfa bulunamadı" />
      <EmptyState message="Aradığınız sayfa yok." action={<Link to="/">Bültenlere dön</Link>} />
    </>
  );
}
