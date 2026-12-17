import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.models import ServiceType
from app.routers import backup, clients, cloudflare, ip_pools, ispconfig, routers, settings as settings_router, vms
from app.services.router_config_service import router_monitor_loop

DEFAULT_SERVICE_TYPES = [
    ("Software cliente", "Applicativo gestionale o software dedicato al cliente"),
    ("Server web e mail", "Hosting web + servizio posta elettronica"),
    ("Server web", "Web server / applicazione web"),
    ("Mailserver", "Server di posta elettronica dedicato"),
    ("ISPConfig", "Server hosting con pannello ISPConfig 3"),
    ("Database server", "Server database dedicato"),
    ("Reverse proxy", "Proxy inverso / bilanciatore di carico"),
    ("Altro", "Altra tipologia di servizio"),
]


def seed_defaults() -> None:
    db = SessionLocal()
    try:
        if db.query(ServiceType).count() == 0:
            for name, desc in DEFAULT_SERVICE_TYPES:
                db.add(ServiceType(name=name, description=desc, is_default=True))
            db.commit()
        elif not db.query(ServiceType).filter(ServiceType.name == "ISPConfig").first():
            db.add(
                ServiceType(
                    name="ISPConfig",
                    description="Server hosting con pannello ISPConfig 3",
                    is_default=True,
                )
            )
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_defaults()
    stop_event = asyncio.Event()
    monitor_task: asyncio.Task | None = None
    if settings.router_monitor_enabled:
        monitor_task = asyncio.create_task(router_monitor_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        if monitor_task is not None:
            try:
                await monitor_task
            except Exception:
                pass


app = FastAPI(
    title="Proxmox & MikroTik IP Manager",
    description="Gestione centralizzata VM/LXC Proxmox, rubrica Fatture in Cloud e classi IP pubblici su MikroTik.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(vms.router)
app.include_router(ip_pools.router)
app.include_router(clients.router)
app.include_router(settings_router.router)
app.include_router(backup.router)
app.include_router(cloudflare.router)
app.include_router(routers.router)
app.include_router(ispconfig.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}


STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
if STATIC_DIR.is_dir():
    assets_dir = STATIC_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (STATIC_DIR / full_path).resolve()
        if full_path and candidate.is_file() and STATIC_DIR.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(STATIC_DIR / "index.html")
