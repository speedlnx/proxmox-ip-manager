from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Client
from app.schemas.schemas import ClientOut, ClientServicesSummaryOut, ClientSyncResult
from app.services.client_services_registry import collect_client_services
from app.services.fattureincloud_service import FattureInCloudClient
from app.services.settings_service import get_runtime_settings, log_audit

router = APIRouter(prefix="/api/clients", tags=["Clients"])


@router.get("", response_model=list[ClientOut])
def list_clients(search: str | None = Query(default=None), db: Session = Depends(get_db)):
    q = db.query(Client)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Client.name.ilike(like),
                Client.vat_number.ilike(like),
                Client.email.ilike(like),
                Client.city.ilike(like),
            )
        )
    return q.order_by(Client.name.asc()).all()


@router.post("/sync", response_model=ClientSyncResult)
async def sync_fic_clients(db: Session = Depends(get_db)):
    cfg = get_runtime_settings(db)
    fic = FattureInCloudClient(cfg)
    try:
        remote_clients = await fic.list_clients()
    except Exception as exc:
        log_audit(db, "FIC_SYNC", "client", f"Errore sync Fatture in Cloud: {exc}", status="error")
        raise HTTPException(status_code=400, detail=f"Errore Fatture in Cloud: {exc}") from exc

    now = datetime.now(timezone.utc)
    imported = 0
    updated = 0

    for rc in remote_clients:
        existing = db.query(Client).filter(Client.fic_id == rc.fic_id).first()
        if existing:
            existing.name = rc.name
            existing.vat_number = rc.vat_number
            existing.tax_code = rc.tax_code
            existing.email = rc.email
            existing.phone = rc.phone
            existing.address = rc.address
            existing.city = rc.city
            existing.country = rc.country
            existing.synced_at = now
            updated += 1
        else:
            db.add(
                Client(
                    fic_id=rc.fic_id,
                    name=rc.name,
                    vat_number=rc.vat_number,
                    tax_code=rc.tax_code,
                    email=rc.email,
                    phone=rc.phone,
                    address=rc.address,
                    city=rc.city,
                    country=rc.country,
                    synced_at=now,
                )
            )
            imported += 1

    db.commit()
    total = db.query(Client).count()
    log_audit(
        db,
        "FIC_SYNC",
        "client",
        f"Sync Fatture in Cloud: {imported} importati, {updated} aggiornati (totale {total}).",
    )
    return ClientSyncResult(imported=imported, updated=updated, total=total)


@router.get("/{client_id}/services", response_model=ClientServicesSummaryOut)
def get_client_services(client_id: int, db: Session = Depends(get_db)):
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Cliente non trovato")
    sections = collect_client_services(db, client_id)
    total = sum(s.count for s in sections)
    return ClientServicesSummaryOut(
        client=ClientOut.model_validate(client),
        total_services=total,
        sections=sections,
    )
