import calendar
from datetime import date, datetime, timezone
from decimal import Decimal

from flask import Blueprint, redirect, render_template, url_for
from flask_login import login_required
from sqlalchemy import func

from app.extensions import db
from app.models import Anggota, Angsuran, Pinjaman, Simpanan

dashboard_bp = Blueprint("dashboard", __name__)


def _month_start(year: int, month: int) -> date:
    return date(year, month, 1)


def _shift_months(base: date, delta: int) -> tuple[int, int]:
    idx = (base.year * 12 + (base.month - 1)) + delta
    return idx // 12, idx % 12 + 1


@dashboard_bp.route("/")
def root():
    return redirect(url_for("dashboard.index"))


@dashboard_bp.route("/dashboard")
@login_required
def index():
    """Dashboard utama: kartu ringkasan, 3 grafik Chart.js, transaksi terbaru, dan tunggakan."""
    today = date.today()
    first_of_month = date(today.year, today.month, 1)

    # 1. Kartu ringkasan
    anggota_aktif = Anggota.query.filter_by(status="aktif").count()

    total_pokok = db.session.query(func.coalesce(func.sum(Anggota.saldo_pokok), 0)).scalar()
    total_wajib = db.session.query(func.coalesce(func.sum(Anggota.saldo_wajib), 0)).scalar()
    total_sukarela = db.session.query(func.coalesce(func.sum(Anggota.saldo_sukarela), 0)).scalar()
    total_simpanan = Decimal(total_pokok) + Decimal(total_wajib) + Decimal(total_sukarela)

    pinjaman_beredar = Decimal(
        db.session.query(func.coalesce(func.sum(Pinjaman.sisa_tagihan), 0))
        .filter(Pinjaman.status == "disetujui")
        .scalar()
    )

    angsuran_bulan_ini = Decimal(
        db.session.query(func.coalesce(func.sum(Angsuran.total_bayar), 0))
        .filter(Angsuran.status == "lunas", Angsuran.tanggal_bayar >= first_of_month)
        .scalar()
    )

    # Daftar anggota menunggak (angsuran belum lunas dan jatuh tempo sudah lewat)
    tunggakan_rows = (
        Angsuran.query
        .join(Pinjaman)
        .join(Anggota)
        .filter(Angsuran.status == "belum_bayar", Angsuran.jatuh_tempo < today, Pinjaman.status == "disetujui")
        .order_by(Angsuran.jatuh_tempo.asc())
        .all()
    )
    anggota_menunggak_ids = {row.pinjaman.anggota_id for row in tunggakan_rows}
    jumlah_menunggak = len(anggota_menunggak_ids)

    # 2. Data 6 bulan terakhir untuk grafik garis & batang
    nama_bulan = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
    labels_bulan = []
    tren_simpanan = []
    tren_angsuran = []
    pinjaman_per_bulan = []

    for offset in range(-5, 1):
        yr, mo = _shift_months(today, offset)
        start_d = date(yr, mo, 1)
        end_d = date(yr, mo, calendar.monthrange(yr, mo)[1])
        start_dt = datetime(yr, mo, 1, 0, 0, 0, tzinfo=timezone.utc)
        end_dt = datetime(yr, mo, calendar.monthrange(yr, mo)[1], 23, 59, 59, tzinfo=timezone.utc)

        labels_bulan.append(f"{nama_bulan[mo - 1]} {yr}")

        sum_simp = (
            db.session.query(func.coalesce(func.sum(Simpanan.nominal), 0))
            .filter(Simpanan.tipe == "setor", Simpanan.created_at >= start_dt, Simpanan.created_at <= end_dt)
            .scalar()
        )
        sum_angs = (
            db.session.query(func.coalesce(func.sum(Angsuran.total_bayar), 0))
            .filter(Angsuran.status == "lunas", Angsuran.tanggal_bayar >= start_d, Angsuran.tanggal_bayar <= end_d)
            .scalar()
        )
        sum_pinj = (
            db.session.query(func.coalesce(func.sum(Pinjaman.jumlah_pokok), 0))
            .filter(Pinjaman.status.in_(["disetujui", "lunas"]),
                    Pinjaman.tanggal_disetujui >= start_d, Pinjaman.tanggal_disetujui <= end_d)
            .scalar()
        )

        tren_simpanan.append(int(sum_simp))
        tren_angsuran.append(int(sum_angs))
        pinjaman_per_bulan.append(int(sum_pinj))

    # 3. 5 Transaksi simpanan terbaru
    transaksi_terbaru = (
        Simpanan.query.order_by(Simpanan.created_at.desc()).limit(5).all()
    )

    return render_template(
        "dashboard/index.html",
        anggota_aktif=anggota_aktif,
        total_simpanan=total_simpanan,
        pinjaman_beredar=pinjaman_beredar,
        angsuran_bulan_ini=angsuran_bulan_ini,
        jumlah_menunggak=jumlah_menunggak,
        labels_bulan=labels_bulan,
        tren_simpanan=tren_simpanan,
        tren_angsuran=tren_angsuran,
        komposisi_simpanan=[int(total_pokok), int(total_wajib), int(total_sukarela)],
        pinjaman_per_bulan=pinjaman_per_bulan,
        transaksi_terbaru=transaksi_terbaru,
        tunggakan_rows=tunggakan_rows[:10],
        today=today,
    )
