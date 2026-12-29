import { useState } from "react";

import { ApiError } from "../../api/client";
import { Button, ErrorState, Select } from "../../ui";
import { listAllMembers, removeMember, ROLES, setRole, type Member, type Role } from "./api";

const MESSAGES: Record<string, string> = {
  last_admin: "Kurumun son yöneticisi kaldırılamaz.",
  stale_record: "Bu üyeyi az önce başkası değiştirdi. Sayfayı yenileyin.",
  successor_required: "Bu üyenin kişileri var. Devralacak üyeyi seçin.",
};

type Props = { member: Member; onChanged: () => void };

export function MemberRow({ member, onChanged }: Props) {
  const [others, setOthers] = useState<Member[] | null>(null); // dolu: çıkarma onayı açık
  const [successor, setSuccessor] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(change: () => Promise<unknown>, done = onChanged) {
    setBusy(true);
    setError("");
    try {
      await change();
      done();
    } catch (reason) {
      setError(MESSAGES[reason instanceof ApiError ? reason.code : ""] ?? "Değişiklik yapılamadı. Yeniden deneyin.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article aria-label={member.name}>
      <h2>{member.name}</h2>
      <p className="ui-muted">{member.email}</p>
      <Select
        label="Rol"
        value={member.role}
        options={ROLES}
        disabled={busy}
        onChange={(e) => run(() => setRole(member.id, { version: member.version, role: e.target.value as Role }))}
      />
      {!others && (
        <Button disabled={busy} onClick={() => run(async () => setOthers(await listAllMembers()), () => {})}>
          Kurumdan çıkar
        </Button>
      )}
      {others && (
        <>
          <Select
            label="Kişilerini devralacak üye"
            value={successor}
            options={[{ value: "", label: "Seçilmedi" }, ...others.filter((m) => m.id !== member.id).map((m) => ({ value: m.id, label: `${m.name} (${m.email})` }))]}
            onChange={(e) => setSuccessor(e.target.value)}
          />
          <Button
            disabled={busy}
            onClick={() => run(() => removeMember(member.id, { version: member.version, successor_id: successor || null }))}
          >
            Çıkarmayı onayla
          </Button>{" "}
          <Button onClick={() => setOthers(null)}>Vazgeç</Button>
        </>
      )}
      {error && <ErrorState message={error} />}
    </article>
  );
}
