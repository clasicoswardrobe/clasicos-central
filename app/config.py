from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://clasicos:clasicos@127.0.0.1:5442/clasicos"
    test_database_url: str = "postgresql+psycopg://clasicos:clasicos@127.0.0.1:5442/clasicos_test"
    data_key: str = ""
    hash_key: str = ""
    backup_key: str = ""
    attachments_dir: str = "./var/attachments"
    backup_dir: str = "./var/backups"
    pg_dump_cmd: str = "docker compose exec -T db pg_dump -U clasicos --no-owner clasicos"
    psql_restore_cmd: str = "docker compose exec -T db psql -q -v ON_ERROR_STOP=1 -U clasicos"
    restore_check_db: str = "clasicos_restore_check"

    owner_username: str = "owner"
    owner_password: str = ""
    owner_full_name: str = "Owner"
    business_name: str = "Clasicos"
    business_address: str = ""
    business_state_code: str = "32"  # default state for seeded locations; editable per location

    cookie_secure: bool = True  # set false only for plain-http LAN testing
    vip_spend_paise: int = 1_000_000  # a customer is VIP once their net spend reaches this (₹10,000)
    daily_expense_budget_paise: int = 1_000_000  # Home compares today's expenses with this (₹10,000); 0 hides it
    session_hours: int = 8
    session_max_hours: int = 24
    idempotency_hours: int = 24
    login_max_failures: int = 5
    login_window_minutes: int = 15
    attachment_max_bytes: int = 10 * 1024 * 1024
    import_max_bytes: int = 50 * 1024 * 1024  # Phase 1b imports; the Shopify products import keeps 20 MB (P8)
    import_retention_years: int = 6  # stored import files may be deleted after this (decision 13, P6)
    average_cost_enabled: bool = False  # weighted average cost; off until the CA accepts it (CA question 17, C-1)
    db_pool_size: int = 20
    db_max_overflow: int = 40


@lru_cache
def get_settings() -> Settings:
    return Settings()
