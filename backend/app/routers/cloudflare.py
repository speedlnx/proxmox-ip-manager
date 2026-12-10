from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import CloudflareDnsRecord, DnsChangeBatch, PublicIp
from app.schemas.schemas import (
    CloudflareDnsRecordOut,
    CloudflareSyncResult,
    DnsChangeBatchOut,
)
from app.services.cloudflare_service import CloudflareClient
from app.services.settings_service import get_runtime_settings, log_audit

router = APIRouter(prefix="/api/cloudflare", tags=["Cloudflare DNS"])


@router.post("/sync", response_model=CloudflareSyncResult)
async def sync_cloudflare_dns(db: Session = Depends(get_db)):
    cfg = get_runtime_settings(db)
    cf = CloudflareClient(cfg)
    try:
        zones_count, records = await cf.list_all_a_records()
    except Exception as exc:
        log_audit(db, "CF_SYNC", "cloudflare", f"Errore sync Cloudflare: {exc}", status="error")
        raise HTTPException(status_code=400, detail=f"Errore Cloudflare: {exc}") from exc

    now = datetime.now(timezone.utc)
    db.query(CloudflareDnsRecord).delete()
    db.flush()

    for rec in records:
        db.add(
            CloudflareDnsRecord(
                zone_id=rec.zone_id,
                zone_name=rec.zone_name,
                record_id=rec.record_id,
                record_name=rec.record_name,
                record_type=rec.record_type,
                content=rec.content,
                proxied=rec.proxied,
                ttl=rec.ttl,
                synced_at=now,
            )
        )
    db.commit()

    pool_ips = {ip.ip_address for ip in db.query(PublicIp).all()}
    matched = sum(1 for r in records if r.content in pool_ips)

    log_audit(
        db,
        "CF_SYNC",
        "cloudflare",
        f"Sync Cloudflare: {zones_count} domini, {len(records)} record A ({matched} corrispondenti ai pool IP).",
    )
    return CloudflareSyncResult(
        zones_count=zones_count,
        records_count=len(records),
        matched_public_ips=matched,
    )


@router.get("/records", response_model=list[CloudflareDnsRecordOut])
def list_cloudflare_records(ip: str | None = None, db: Session = Depends(get_db)):
    q = db.query(CloudflareDnsRecord)
    if ip:
        q = q.filter(CloudflareDnsRecord.content == ip.strip())
    return q.order_by(CloudflareDnsRecord.zone_name.asc(), CloudflareDnsRecord.record_name.asc()).all()


@router.get("/batches", response_model=list[DnsChangeBatchOut])
def list_dns_batches(limit: int = 50, db: Session = Depends(get_db)):
    return (
        db.query(DnsChangeBatch)
        .options(joinedload(DnsChangeBatch.items))
        .order_by(DnsChangeBatch.created_at.desc())
        .limit(limit)
        .all()
    )


@router.post("/batches/{batch_id}/rollback", response_model=DnsChangeBatchOut)
async def rollback_dns_batch(batch_id: int, db: Session = Depends(get_db)):
    batch = (
        db.query(DnsChangeBatch)
        .options(joinedload(DnsChangeBatch.items))
        .filter(DnsChangeBatch.id == batch_id)
        .first()
    )
    if not batch:
        raise HTTPException(status_code=404, detail="Operazione di cambio DNS non trovata")
    if batch.status == "rolled_back":
        raise HTTPException(status_code=400, detail="Questa operazione DNS è già stata annullata (rollback).")

    cfg = get_runtime_settings(db)
    cf = CloudflareClient(cfg)
    try:
        cf.validate_config()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    any_failed = False
    reverted_count = 0
    for item in batch.items:
        if item.status != "updated":
            continue
        try:
            await cf.update_dns_record_content(item.zone_id, item.record_id, item.old_content)
            item.status = "rolled_back"
            item.error = None
            reverted_count += 1
            cached = (
                db.query(CloudflareDnsRecord)
                .filter(CloudflareDnsRecord.record_id == item.record_id)
                .first()
            )
            if cached:
                cached.content = item.old_content
        except Exception as exc:
            item.status = "rollback_failed"
            item.error = str(exc)
            any_failed = True

    batch.status = "partial" if any_failed else "rolled_back"
    if not any_failed:
        batch.rolled_back_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(batch)

    log_audit(
        db,
        "CF_DNS_ROLLBACK",
        "dns_batch",
        f"Rollback DNS batch #{batch.id} ({batch.vm_name}: {batch.new_ip} -> {batch.old_ip}): {reverted_count} record ripristinati.",
        str(batch.id),
        status="error" if any_failed else "success",
    )
    return batch
