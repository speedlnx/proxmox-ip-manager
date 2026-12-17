from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite:///./proxmox_manager.db"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Proxmox VE
    proxmox_host: str = ""
    proxmox_token_id: str = ""
    proxmox_token_secret: str = ""
    proxmox_verify_ssl: bool = False

    # Fatture in Cloud
    fic_access_token: str = ""
    fic_company_id: str = ""

    # Cloudflare
    cloudflare_api_token: str = ""

    # MikroTik
    mikrotik_host: str = ""
    mikrotik_port: int = 8728
    mikrotik_use_rest: bool = False
    mikrotik_rest_url: str = ""
    mikrotik_username: str = "admin"
    mikrotik_password: str = ""
    mikrotik_use_ssl: bool = False
    mikrotik_verify_ssl: bool = False
    mikrotik_default_interface: str = "ether1"

    # Customer routers & config backup monitor
    router_backups_dir: str = ""
    router_monitor_enabled: bool = True
    router_monitor_poll_seconds: int = 60


settings = Settings()
