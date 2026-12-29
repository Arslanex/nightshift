import { useState } from "react";
import { useNavigate } from "react-router";

import { useData } from "../api/use-data";
import { switchTenant } from "../features/auth/api";
import { useAuth, useSession } from "../features/auth/session";
import { acceptInvitation, listMyInvitations, roleLabel } from "../features/members/api";
import { listTenants } from "../features/tenants/api";
import { TenantForm } from "../features/tenants/TenantForm";
import { Button, EmptyState, ErrorState, LoadingState, PageHeader } from "../ui";

// Kurum seçimi, bekleyen davetler ve yeni kurum. Kurumu seçili olmayan kişi hangi adresi açarsa bunu görür.
export function TenantListPage() {
  const { tenant: selected } = useSession();
  const { enter } = useAuth();
  const navigate = useNavigate();
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  const tenants = useData(listTenants, `tenants-${revision}`);
  const invitations = useData(listMyInvitations, `my-invitations-${revision}`);

  async function onSelect(id: string) {
    setError("");
    try {
      const session = await switchTenant({ tenant_id: id });
      if (selected) navigate("/"); // kurumu yokken gelen kişi istediği adreste kalır
      enter(session);
    } catch {
      setError("Kuruma geçilemedi. Sayfayı yenileyin.");
    }
  }

  async function onAccept(id: string) {
    setError("");
    try {
      await acceptInvitation(id);
      setRevision((n) => n + 1);
    } catch {
      setError("Davet kabul edilemedi; süresi dolmuş veya geri alınmış olabilir.");
    }
  }

  return (
    <>
      <PageHeader title="Kurumlar" lead={selected ? `Şu an ${selected.name} içindesiniz.` : "Çalışacağınız kurumu seçin."} />
      {error && <ErrorState message={error} />}
      {tenants.status === "loading" && <LoadingState />}
      {tenants.status === "error" && <ErrorState message="Kurumlar yüklenemedi. Sayfayı yenileyin." />}
      {tenants.status === "ready" && tenants.data.total === 0 && <EmptyState message="Henüz bir kurumda değilsiniz." />}
      {tenants.status === "ready" && (
        <ul>
          {tenants.data.items.map((tenant) => (
            <li key={tenant.id}>
              {tenant.status !== "active" && `${tenant.name} · kullanımı durdurulmuş`}
              {tenant.status === "active" && tenant.id === selected?.id && `${tenant.name} · seçili`}
              {tenant.status === "active" && tenant.id !== selected?.id && (
                <Button onClick={() => onSelect(tenant.id)}>{tenant.name}</Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {invitations.status === "error" && <ErrorState message="Davetler yüklenemedi. Sayfayı yenileyin." />}
      {invitations.status === "ready" && invitations.data.total > 0 && (
        <>
          <h2>Davetler</h2>
          <ul>
            {invitations.data.items.map((invitation) => (
              <li key={invitation.id}>
                {invitation.tenant_name} · {roleLabel(invitation.role)}{" "}
                <Button aria-label={`${invitation.tenant_name} davetini kabul et`} onClick={() => onAccept(invitation.id)}>
                  Kabul et
                </Button>
              </li>
            ))}
          </ul>
        </>
      )}
      <TenantForm onCreated={(tenant) => onSelect(tenant.id)} />
    </>
  );
}
