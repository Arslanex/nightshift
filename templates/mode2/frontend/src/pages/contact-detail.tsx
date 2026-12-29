import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { useData } from "../api/use-data";
import { useSession } from "../features/auth/session";
import { archiveContact, getContact, updateContact, type Contact } from "../features/contacts/api";
import { ContactForm } from "../features/contacts/ContactForm";
import { Button, ErrorState, LoadingState, PageHeader } from "../ui";

const back = <Link to="/">Kişilere dön</Link>;

export function ContactDetailPage() {
  const { id = "" } = useParams();
  const contact = useData(() => getContact(id), id);

  if (contact.status === "loading") return <LoadingState />;
  if (contact.status === "error") {
    const missing = contact.error.status === 404;
    return <ErrorState message={missing ? "Bu kişi yok." : "Kişi yüklenemedi. Sayfayı yenileyin."} action={back} />;
  }
  return <Loaded key={id} loaded={contact.data} />;
}

function Loaded({ loaded }: { loaded: Contact }) {
  const [contact, setContact] = useState(loaded); // her kayıttan sonra yeni sürüm burada tutulur
  const [failed, setFailed] = useState(false);
  const { can_archive_contacts } = useSession();
  const navigate = useNavigate();

  async function onArchive() {
    setFailed(false);
    try {
      await archiveContact(contact.id, { version: contact.version });
      navigate("/");
    } catch {
      setFailed(true);
    }
  }

  return (
    <>
      <PageHeader title={contact.name} lead={contact.archived_at ? "Arşivlenmiş" : undefined} />
      {!contact.archived_at && (
        <>
          <ContactForm
            contact={contact}
            action="Kaydet"
            save={(values) => updateContact(contact.id, { ...values, version: contact.version }).then(setContact)}
          />
          {failed && <ErrorState message="Arşivlenemedi. Sayfayı yenileyip tekrar deneyin." />}
          {can_archive_contacts && <Button onClick={onArchive}>Arşivle</Button>}
        </>
      )}
      <p>{back}</p>
    </>
  );
}
