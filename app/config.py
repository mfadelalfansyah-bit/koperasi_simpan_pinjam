import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _normalize_db_url(url: str | None) -> str | None:
    """Normalisasi prefix postgres:// menjadi postgresql:// untuk SQLAlchemy."""
    if not url:
        return None
    url = url.strip().strip("'\"")
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url


class Config:
    """Konfigurasi utama aplikasi Koperasi Simpan Pinjam."""

    FLASK_ENV = os.environ.get("FLASK_ENV", "production").lower()
    IS_PROD = FLASK_ENV == "production"
    DEBUG = os.environ.get("DEBUG", "False").lower() in ("true", "1", "yes") and not IS_PROD

    SECRET_KEY = os.environ.get("SECRET_KEY")
    if not SECRET_KEY:
        if IS_PROD:
            raise RuntimeError("SECRET_KEY wajib diisi pada environment produksi!")
        SECRET_KEY = "dev-only-secret-key-jangan-dipakai-di-produksi"

    _raw_db_url = _normalize_db_url(os.environ.get("DATABASE_URL"))
    if IS_PROD:
        if not _raw_db_url or not _raw_db_url.startswith("postgresql"):
            raise RuntimeError("Produksi wajib menggunakan PostgreSQL melalui variabel DATABASE_URL!")
        SQLALCHEMY_DATABASE_URI = _raw_db_url
    else:
        default_sqlite = f"sqlite:///{(BASE_DIR / 'instance' / 'koperasi.db').as_posix()}"
        SQLALCHEMY_DATABASE_URI = _raw_db_url or default_sqlite

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,  # Mencegah error koneksi terputus pada serverless DB (Neon)
    }

    # Pengaturan keamanan cookie sesi
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_PROD

    # CSRF & Rate Limiter
    WTF_CSRF_ENABLED = True
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
