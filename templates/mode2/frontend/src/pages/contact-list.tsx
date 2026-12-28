import { useState } from "react";
import { Link } from "react-router";

import { useData } from "../api/use-data";
import { createContact, listContacts, PAGE_SIZE } from "../features/contacts/api";
import { ContactForm } from "../features/contacts/ContactForm";
import { EmptyState, ErrorState, LoadingState, PageHeader, Pager } from "../ui";

export function ContactListPage() {
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const contacts = useData(() => listContacts(offset), `contacts-${offset}-${revision}`);

  return (
    <>
      <PageHeader title="Kişiler" />
      {contacts.status === "loading" && <LoadingState />}
      {contacts.status === "error" && <ErrorState message="Kişiler yüklenemedi. Sayfayı yenileyin." />}
      {contacts.status === "ready" && contacts.data.total === 0 && <EmptyState message="Henüz kişi yok." />}
      {contacts.status === "ready" && contacts.data.total > 0 && (
        <>
          <ul>
            {contacts.data.items.map((contact) => (
              <li key={contact.id}>
                <Link to={`/contacts/${contact.id}`}>{contact.name}</Link>
              </li>
            ))}
          </ul>
          <Pager offset={offset} size={PAGE_SIZE} total={contacts.data.total} onMove={setOffset} />
        </>
      )}
      <h2>Yeni kişi</h2>
      <ContactForm action="Kişi ekle" save={(values) => createContact(values).then(() => setRevision((n) => n + 1))} />
    </>
  );
}
