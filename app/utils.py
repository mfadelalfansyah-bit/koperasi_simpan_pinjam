from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from functools import wraps

from flask import abort, request
from flask_login import current_user

from app.extensions import db
from app.models import AuditLog


def format_rupiah(value) -> str:
    """Format angka Decimal/int menjadi string Rupiah, contoh: Rp 1.250.000."""
    if value is None:
        return "Rp 0"
    amount = int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    sign = "-" if amount < 0 else ""
    formatted = f"{abs(amount):,}".replace(",", ".")
    return f"{sign}Rp {formatted}"


def parse_rupiah_int(raw_value: str) -> Decimal:
    """Konversi input angka rupiah menjadi Decimal bulat non-negatif."""
    cleaned = str(raw_value).strip().replace(".", "").replace(",", "")
    if not cleaned.isdigit():
        raise ValueError("Nominal harus berupa angka bulat positif.")
    return Decimal(cleaned)


def role_required(*roles):
    """Decorator pembatas hak akses berdasarkan role user (admin / petugas)."""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                abort(401)
            if current_user.role not in roles:
                abort(403)
            return func(*args, **kwargs)
        return wrapper
    return decorator


def catat_audit(aksi: str, entitas: str, entitas_id: int | None = None, detail: str = "") -> None:
    """Simpan jejak aktivitas penting ke tabel audit_logs."""
    user_id = current_user.id if current_user.is_authenticated else None
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "-")
    if "," in ip:
        ip = ip.split(",")[0].strip()

    log = AuditLog(
        user_id=user_id,
        aksi=aksi,
        entitas=entitas,
        entitas_id=entitas_id,
        detail=detail,
        ip_address=ip[:64],
        created_at=datetime.now(timezone.utc),
    )
    db.session.add(log)
