import csv
import io
from datetime import date

from flask import Blueprint, Response, render_template
from flask_login import login_required

from app.models import Anggota, Angsuran, AuditLog, Pinjaman, Simpanan
from app.utils import role_required

laporan_bp = Blueprint("laporan", __name__)


def _csv_response(filename: str, headers: list[str], rows: list[list]) -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@laporan_bp.route("/laporan")
@login_required
def index():
    """Halaman laporan: rekap simpanan per anggota, pinjaman berjalan, dan tunggakan."""
    today = date.today()
    rekap_anggota = Anggota.query.order_by(Anggota.kode_anggota.asc()).all()
    pinjaman_berjalan = Pinjaman.query.filter_by(status="disetujui").order_by(Pinjaman.id.desc()).all()
    tunggakan = (
        Angsuran.query
        .join(Pinjaman)
        .filter(Angsuran.status == "belum_bayar", Angsuran.jatuh_tempo < today, Pinjaman.status == "disetujui")
        .order_by(Angsuran.jatuh_tempo.asc())
        .all()
    )
    return render_template(
        "laporan/index.html",
        rekap_anggota=rekap_anggota,
        pinjaman_berjalan=pinjaman_berjalan,
        tunggakan=tunggakan,
        today=today,
    )


@laporan_bp.route("/laporan/export/simpanan.csv")
@login_required
def export_simpanan():
    rows = []
    for s in Simpanan.query.order_by(Simpanan.created_at.desc()).all():
        rows.append([
            s.kode_transaksi,
            s.created_at.strftime("%Y-%m-%d %H:%M"),
            s.anggota.kode_anggota,
            s.anggota.nama,
            s.jenis,
            s.tipe,
            int(s.nominal),
            int(s.saldo_setelah),
            s.keterangan,
        ])
    return _csv_response(
        "laporan_simpanan.csv",
        ["Kode", "Tanggal", "Kode Anggota", "Nama", "Jenis", "Tipe", "Nominal", "Saldo Setelah", "Keterangan"],
        rows,
    )


@laporan_bp.route("/laporan/export/pinjaman.csv")
@login_required
def export_pinjaman():
    rows = []
    for p in Pinjaman.query.order_by(Pinjaman.id.desc()).all():
        rows.append([
            p.kode_pinjaman,
            p.anggota.kode_anggota,
            p.anggota.nama,
            int(p.jumlah_pokok),
            p.tenor_bulan,
            str(p.bunga_persen_per_bulan),
            int(p.total_tagihan),
            int(p.sisa_tagihan),
            p.status,
            p.tanggal_pengajuan.isoformat(),
        ])
    return _csv_response(
        "laporan_pinjaman.csv",
        ["Kode Pinjaman", "Kode Anggota", "Nama", "Pokok", "Tenor (Bln)", "Bunga (%)", "Total Tagihan", "Sisa Tagihan", "Status", "Tgl Pengajuan"],
        rows,
    )


@laporan_bp.route("/laporan/export/tunggakan.csv")
@login_required
def export_tunggakan():
    today = date.today()
    tunggakan = (
        Angsuran.query
        .join(Pinjaman)
        .filter(Angsuran.status == "belum_bayar", Angsuran.jatuh_tempo < today, Pinjaman.status == "disetujui")
        .order_by(Angsuran.jatuh_tempo.asc())
        .all()
    )
    rows = []
    for a in tunggakan:
        hari_telat = (today - a.jatuh_tempo).days
        rows.append([
            a.kode_angsuran,
            a.pinjaman.kode_pinjaman,
            a.pinjaman.anggota.kode_anggota,
            a.pinjaman.anggota.nama,
            a.angsuran_ke,
            a.jatuh_tempo.isoformat(),
            hari_telat,
            int(a.pokok_tagihan + a.bunga_tagihan),
        ])
    return _csv_response(
        "laporan_tunggakan.csv",
        ["Kode Angsuran", "Kode Pinjaman", "Kode Anggota", "Nama", "Angsuran Ke", "Jatuh Tempo", "Hari Telat", "Tagihan"],
        rows,
    )


@laporan_bp.route("/audit-log")
@login_required
@role_required("admin")
def audit_log():
    """Daftar jejak audit aktivitas sistem (khusus admin)."""
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(200).all()
    return render_template("laporan/audit.html", logs=logs)
