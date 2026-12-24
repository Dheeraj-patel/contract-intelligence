from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.db import Client, Contact

# Inke domain se company pehchaan nahi sakte (gmail.com = lakhon log)
PUBLIC_DOMAINS = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com",
                  "icloud.com", "rediffmail.com"}

def normalize_domain(value: str) -> str | None:
    d = value.strip().lower().split("@")[-1].removeprefix("www.")
    return None if d in PUBLIC_DOMAINS else d

def get_or_create_client(session: Session, tenant_id: str, name: str,
                         email_domain: str | None) -> Client:
    domain = normalize_domain(email_domain) if email_domain else None
    stmt = select(Client).where(Client.tenant_id == tenant_id)
    if domain:
        stmt = stmt.where(Client.email_domain == domain)
    else:
        stmt = stmt.where(func.lower(Client.name) == name.strip().lower())
    client = session.scalar(stmt)
    if client:
        return client
    client = Client(tenant_id=tenant_id, name=name.strip(), email_domain=domain)
    session.add(client)
    session.flush()                     # client.id turant chahiye
    return client

def add_contacts(session: Session, tenant_id: str, client_id: str, emails: list[str]) -> None:
    for email in emails:
        exists = session.scalar(select(Contact).where(
            Contact.tenant_id == tenant_id, Contact.email == email))
        if not exists:
            session.add(Contact(tenant_id=tenant_id, client_id=client_id, email=email))

def lookup_by_email(session: Session, tenant_id: str, email: str) -> Client | None:
    email = email.strip().lower()
    # 1. Exact contact match (sabse pakka)
    contact = session.scalar(select(Contact).where(
        Contact.tenant_id == tenant_id, Contact.email == email))
    if contact:
        return session.get(Client, contact.client_id)
    # 2. Domain match (company ka koi bhi employee)
    domain = normalize_domain(email)
    if not domain:
        return None                     # anjaan gmail address = pehchaan nahi
    return session.scalar(select(Client).where(
        Client.tenant_id == tenant_id, Client.email_domain == domain))