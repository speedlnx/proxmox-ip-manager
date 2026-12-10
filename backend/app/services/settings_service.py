from sqlalchemy.orm import Session

from app.config import settings as env_settings
from app.models import AuditLog, IntegrationSetting
from app.schemas.schemas import IntegrationSettingsIn, IntegrationSettingsOut

SETTING_KEYS = [
    "proxmox_host",
    "proxmox_token_id",
    "proxmox_token_secret",
    "proxmox_verify_ssl",
    "fic_access_token",
    "fic_company_id",
    "cloudflare_api_token",
    "mikrotik_host",
    "mikrotik_port",
    "mikrotik_use_rest",
    "mikrotik_rest_url",
    "mikrotik_username",
    "mikrotik_password",
    "mikrotik_use_ssl",
    "mikrotik_verify_ssl",
    "mikrotik_default_interface",
]


def _parse_bool(val: str | bool) -> bool:
    if isinstance(val, bool):
        return val
    return val.strip().lower() in {"1", "true", "yes", "on"}


def get_runtime_settings(db: Session) -> IntegrationSettingsOut:
    """Return effective integration settings (DB values override .env defaults)."""
    rows = {r.key: r.value for r in db.query(IntegrationSetting).all()}
    data: dict = {}
    for key in SETTING_KEYS:
        env_val = getattr(env_settings, key)
        raw = rows.get(key, env_val)
        if isinstance(env_val, bool):
            data[key] = _parse_bool(raw)
        elif isinstance(env_val, int):
            try:
                data[key] = int(raw)
            except (TypeError, ValueError):
                data[key] = env_val
        else:
            data[key] = str(raw) if raw is not None else ""
    return IntegrationSettingsOut(**data)


def save_runtime_settings(db: Session, payload: IntegrationSettingsIn) -> IntegrationSettingsOut:
    """Persist integration settings to the database."""
    dump = payload.model_dump()
    for key in SETTING_KEYS:
        val_str = str(dump[key])
        existing = db.get(IntegrationSetting, key)
        if existing:
            existing.value = val_str
        else:
            db.add(IntegrationSetting(key=key, value=val_str))
    db.commit()
    return get_runtime_settings(db)


def log_audit(
    db: Session,
    action: str,
    entity_type: str,
    details: str,
    entity_id: str | None = None,
    status: str = "success",
) -> None:
    db.add(
        AuditLog(
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
            status=status,
        )
    )
    db.commit()
