from datetime import date, datetime, timezone
from decimal import Decimal

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, login_manager


class User(UserMixin, db.Model):
    """Akun pengguna sistem (admin dan petugas)."""
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False, index=True)
    nama_lengkap = db.Column(db.String(100), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="petugas")  # admin | petugas
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


@login_manager.user_loader
def load_user(user_id: str):
    return db.session.get(User, int(user_id))


class Anggota(db.Model):
    """Data anggota koperasi simpan pinjam."""
    __tablename__ = "anggota"

    id = db.Column(db.Integer, primary_key=True)
    kode_anggota = db.Column(db.String(20), unique=True, nullable=False, index=True)
    nama = db.Column(db.String(120), nullable=False, index=True)
    nik = db.Column(db.String(20), unique=True, nullable=False)
    no_hp = db.Column(db.String(20), nullable=False)
    alamat = db.Column(db.Text, nullable=False)
    tanggal_daftar = db.Column(db.Date, nullable=False, default=date.today)
    status = db.Column(db.String(15), nullable=False, default="aktif")  # aktif | nonaktif

    # Saldo simpanan per jenis dalam rupiah bulat (Decimal)
    saldo_pokok = db.Column(db.Numeric(15, 0), nullable=False, default=Decimal("0"))
    saldo_wajib = db.Column(db.Numeric(15, 0), nullable=False, default=Decimal("0"))
    saldo_sukarela = db.Column(db.Numeric(15, 0), nullable=False, default=Decimal("0"))

    simpanan_list = db.relationship("Simpanan", back_populates="anggota", lazy="dynamic")
    pinjaman_list = db.relationship("Pinjaman", back_populates="anggota", lazy="dynamic")

    @property
    def total_saldo(self) -> Decimal:
        return (self.saldo_pokok or Decimal("0")) + (self.saldo_wajib or Decimal("0")) + (self.saldo_sukarela or Decimal("0"))


class Simpanan(db.Model):
    """Transaksi setoran dan penarikan simpanan (pokok, wajib, sukarela)."""
    __tablename__ = "simpanan"

    id = db.Column(db.Integer, primary_key=True)
    kode_transaksi = db.Column(db.String(30), unique=True, nullable=False, index=True)
    anggota_id = db.Column(db.Integer, db.ForeignKey("anggota.id"), nullable=False, index=True)
    jenis = db.Column(db.String(20), nullable=False)  # pokok | wajib | sukarela
    tipe = db.Column(db.String(10), nullable=False)   # setor | tarik
    nominal = db.Column(db.Numeric(15, 0), nullable=False)
    saldo_setelah = db.Column(db.Numeric(15, 0), nullable=False)
    keterangan = db.Column(db.String(255), default="")
    petugas_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    anggota = db.relationship("Anggota", back_populates="simpanan_list")
    petugas = db.relationship("User")


class Pinjaman(db.Model):
    """Pengajuan dan data pinjaman anggota."""
    __tablename__ = "pinjaman"

    id = db.Column(db.Integer, primary_key=True)
    kode_pinjaman = db.Column(db.String(30), unique=True, nullable=False, index=True)
    anggota_id = db.Column(db.Integer, db.ForeignKey("anggota.id"), nullable=False, index=True)
    jumlah_pokok = db.Column(db.Numeric(15, 0), nullable=False)
    tenor_bulan = db.Column(db.Integer, nullable=False)
    bunga_persen_per_bulan = db.Column(db.Numeric(5, 2), nullable=False)
    total_bunga = db.Column(db.Numeric(15, 0), nullable=False)
    total_tagihan = db.Column(db.Numeric(15, 0), nullable=False)
    sisa_tagihan = db.Column(db.Numeric(15, 0), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)  # pending | disetujui | ditolak | lunas
    tanggal_pengajuan = db.Column(db.Date, nullable=False, default=date.today)
    tanggal_disetujui = db.Column(db.Date, nullable=True)
    disetujui_oleh = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    catatan = db.Column(db.Text, default="")

    anggota = db.relationship("Anggota", back_populates="pinjaman_list")
    approver = db.relationship("User", foreign_keys=[disetujui_oleh])
    angsuran_list = db.relationship("Angsuran", back_populates="pinjaman", order_by="Angsuran.angsuran_ke", cascade="all, delete-orphan")


class Angsuran(db.Model):
    """Jadwal dan pembayaran angsuran pinjaman."""
    __tablename__ = "angsuran"

    id = db.Column(db.Integer, primary_key=True)
    kode_angsuran = db.Column(db.String(30), unique=True, nullable=False, index=True)
    pinjaman_id = db.Column(db.Integer, db.ForeignKey("pinjaman.id"), nullable=False, index=True)
    angsuran_ke = db.Column(db.Integer, nullable=False)
    jatuh_tempo = db.Column(db.Date, nullable=False, index=True)
    pokok_tagihan = db.Column(db.Numeric(15, 0), nullable=False)
    bunga_tagihan = db.Column(db.Numeric(15, 0), nullable=False)
    denda = db.Column(db.Numeric(15, 0), nullable=False, default=Decimal("0"))
    total_bayar = db.Column(db.Numeric(15, 0), nullable=False, default=Decimal("0"))
    status = db.Column(db.String(20), nullable=False, default="belum_bayar", index=True)  # belum_bayar | lunas
    tanggal_bayar = db.Column(db.Date, nullable=True)
    petugas_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    pinjaman = db.relationship("Pinjaman", back_populates="angsuran_list")
    petugas = db.relationship("User")


class AuditLog(db.Model):
    """Catatan audit sederhana untuk aksi penting."""
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    aksi = db.Column(db.String(60), nullable=False)
    entitas = db.Column(db.String(40), nullable=False)
    entitas_id = db.Column(db.Integer, nullable=True)
    detail = db.Column(db.Text, default="")
    ip_address = db.Column(db.String(64), default="-")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    user = db.relationship("User")
