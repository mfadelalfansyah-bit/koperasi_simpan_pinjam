import calendar
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Anggota, Angsuran, Pinjaman
from app.utils import catat_audit, format_rupiah, parse_rupiah_int, role_required

pinjaman_bp = Blueprint("pinjaman", __name__, url_prefix="/pinjaman")


def _add_months(start_date: date, months: int) -> date:
    month = start_date.month - 1 + months
    year = start_date.year + month // 12
    month = month % 12 + 1
    day = min(start_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _generate_kode_pinjaman() -> str:
    last = Pinjaman.query.order_by(Pinjaman.id.desc()).first()
    next_num = (last.id + 1) if last else 1
    return f"PJM-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{next_num:04d}"


def _hitung_denda(angsuran: Angsuran, tgl_bayar: date) -> Decimal:
    """Denda sederhana: 0,1% per hari keterlambatan dari angsuran bulanan (maks 20%)."""
    if tgl_bayar <= angsuran.jatuh_tempo:
        return Decimal("0")
    hari_telat = (tgl_bayar - angsuran.jatuh_tempo).days
    angsuran_bulanan = Decimal(angsuran.pokok_tagihan) + Decimal(angsuran.bunga_tagihan)
    denda = (angsuran_bulanan * Decimal("0.001") * Decimal(hari_telat)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    maks_denda = (angsuran_bulanan * Decimal("0.20")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return min(denda, maks_denda)


@pinjaman_bp.route("/")
@login_required
def list_pinjaman():
    """Daftar pinjaman dan statusnya."""
    status = request.args.get("status", "").strip()
    query = Pinjaman.query
    if status in ("pending", "disetujui", "ditolak", "lunas"):
        query = query.filter(Pinjaman.status == status)
    daftar = query.order_by(Pinjaman.id.desc()).all()
    return render_template("pinjaman/list.html", daftar=daftar, status=status)


@pinjaman_bp.route("/ajukan", methods=["GET", "POST"])
@login_required
def ajukan():
    """Ajukan pinjaman baru dengan perhitungan bunga flat per bulan."""
    anggota_aktif = Anggota.query.filter_by(status="aktif").order_by(Anggota.nama.asc()).all()

    if request.method == "POST":
        anggota_id = request.form.get("anggota_id", type=int)
        tenor = request.form.get("tenor_bulan", type=int)
        bunga_str = request.form.get("bunga_persen", "1.5").strip().replace(",", ".")
        catatan = request.form.get("catatan", "").strip()

        anggota = Anggota.query.get(anggota_id) if anggota_id else None
        if not anggota or anggota.status != "aktif":
            flash("Pilih anggota aktif yang valid.", "danger")
            return render_template("pinjaman/form.html", anggota_list=anggota_aktif)

        try:
            jumlah_pokok = parse_rupiah_int(request.form.get("jumlah_pokok", "0"))
            if jumlah_pokok < Decimal("100000"):
                raise ValueError("Minimal pengajuan pinjaman adalah Rp 100.000.")
            if not tenor or tenor < 1 or tenor > 60:
                raise ValueError("Tenor harus antara 1 sampai 60 bulan.")
            bunga_pct = Decimal(bunga_str)
            if bunga_pct < Decimal("0") or bunga_pct > Decimal("10"):
                raise ValueError("Bunga flat per bulan harus antara 0% sampai 10%.")
        except Exception as err:
            flash(f"Input tidak valid: {err}", "danger")
            return render_template("pinjaman/form.html", anggota_list=anggota_aktif)

        bunga_per_bulan = (jumlah_pokok * bunga_pct / Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
        total_bunga = bunga_per_bulan * tenor
        total_tagihan = jumlah_pokok + total_bunga

        pinjaman = Pinjaman(
            kode_pinjaman=_generate_kode_pinjaman(),
            anggota_id=anggota.id,
            jumlah_pokok=jumlah_pokok,
            tenor_bulan=tenor,
            bunga_persen_per_bulan=bunga_pct,
            total_bunga=total_bunga,
            total_tagihan=total_tagihan,
            sisa_tagihan=total_tagihan,
            status="pending",
            tanggal_pengajuan=date.today(),
            catatan=catatan,
        )
        db.session.add(pinjaman)
        db.session.flush()
        catat_audit(
            "AJUKAN_PINJAMAN",
            "Pinjaman",
            pinjaman.id,
            f"Pengajuan {pinjaman.kode_pinjaman} sebesar {format_rupiah(jumlah_pokok)} ({tenor} bln)",
        )
        db.session.commit()

        flash(f"Pengajuan pinjaman {pinjaman.kode_pinjaman} berhasil dibuat (menunggu persetujuan admin).", "success")
        return redirect(url_for("pinjaman.detail", pinjaman_id=pinjaman.id))

    return render_template("pinjaman/form.html", anggota_list=anggota_aktif)


@pinjaman_bp.route("/<int:pinjaman_id>")
@login_required
def detail(pinjaman_id: int):
    """Detail pinjaman beserta jadwal angsuran dan estimasi denda hari ini."""
    pinjaman = Pinjaman.query.get_or_404(pinjaman_id)
    today = date.today()
    estimasi_denda = {
        ang.id: _hitung_denda(ang, today) if ang.status == "belum_bayar" else Decimal(ang.denda)
        for ang in pinjaman.angsuran_list
    }
    return render_template("pinjaman/detail.html", pinjaman=pinjaman, estimasi_denda=estimasi_denda, today=today)


@pinjaman_bp.route("/<int:pinjaman_id>/setujui", methods=["POST"])
@login_required
@role_required("admin")
def setujui(pinjaman_id: int):
    """Persetujuan pinjaman khusus admin: membuat jadwal angsuran otomatis."""
    pinjaman = Pinjaman.query.get_or_404(pinjaman_id)
    if pinjaman.status != "pending":
        flash("Hanya pinjaman berstatus pending yang dapat disetujui.", "warning")
        return redirect(url_for("pinjaman.detail", pinjaman_id=pinjaman.id))

    tgl_setuju = date.today()
    pinjaman.status = "disetujui"
    pinjaman.tanggal_disetujui = tgl_setuju
    pinjaman.disetujui_oleh = current_user.id

    pokok = Decimal(pinjaman.jumlah_pokok)
    tenor = pinjaman.tenor_bulan
    pokok_bulanan = pokok // tenor
    sisa_pembulatan = pokok - (pokok_bulanan * tenor)
    bunga_bulanan = (Decimal(pinjaman.total_bunga) // tenor)

    for ke in range(1, tenor + 1):
        pokok_ke = pokok_bulanan + (sisa_pembulatan if ke == tenor else Decimal("0"))
        ang = Angsuran(
            kode_angsuran=f"ANG-{pinjaman.id:04d}-{ke:02d}",
            pinjaman_id=pinjaman.id,
            angsuran_ke=ke,
            jatuh_tempo=_add_months(tgl_setuju, ke),
            pokok_tagihan=pokok_ke,
            bunga_tagihan=bunga_bulanan,
            denda=Decimal("0"),
            total_bayar=Decimal("0"),
            status="belum_bayar",
        )
        db.session.add(ang)

    catat_audit("APPROVE_PINJAMAN", "Pinjaman", pinjaman.id, f"Setujui pinjaman {pinjaman.kode_pinjaman}")
    db.session.commit()
    flash(f"Pinjaman {pinjaman.kode_pinjaman} disetujui dan {tenor} jadwal angsuran telah dibuat.", "success")
    return redirect(url_for("pinjaman.detail", pinjaman_id=pinjaman.id))


@pinjaman_bp.route("/<int:pinjaman_id>/tolak", methods=["POST"])
@login_required
@role_required("admin")
def tolak(pinjaman_id: int):
    """Penolakan pinjaman khusus admin."""
    pinjaman = Pinjaman.query.get_or_404(pinjaman_id)
    if pinjaman.status != "pending":
        flash("Hanya pinjaman berstatus pending yang dapat ditolak.", "warning")
        return redirect(url_for("pinjaman.detail", pinjaman_id=pinjaman.id))

    pinjaman.status = "ditolak"
    pinjaman.sisa_tagihan = Decimal("0")
    pinjaman.disetujui_oleh = current_user.id
    catat_audit("REJECT_PINJAMAN", "Pinjaman", pinjaman.id, f"Tolak pinjaman {pinjaman.kode_pinjaman}")
    db.session.commit()
    flash(f"Pinjaman {pinjaman.kode_pinjaman} telah ditolak.", "info")
    return redirect(url_for("pinjaman.detail", pinjaman_id=pinjaman.id))


@pinjaman_bp.route("/angsuran/<int:angsuran_id>/bayar", methods=["POST"])
@login_required
def bayar_angsuran(angsuran_id: int):
    """Catat pembayaran angsuran beserta denda keterlambatan dan cek pelunasan otomatis."""
    ang = Angsuran.query.get_or_404(angsuran_id)
    pinjaman = ang.pinjaman

    if pinjaman.status != "disetujui" or ang.status == "lunas":
        flash("Angsuran ini tidak dapat dibayar.", "warning")
        return redirect(url_for("pinjaman.detail", pinjaman_id=pinjaman.id))

    tgl_bayar = date.today()
    denda = _hitung_denda(ang, tgl_bayar)
    angsuran_pokok_bunga = Decimal(ang.pokok_tagihan) + Decimal(ang.bunga_tagihan)
    total_bayar = angsuran_pokok_bunga + denda

    ang.denda = denda
    ang.total_bayar = total_bayar
    ang.status = "lunas"
    ang.tanggal_bayar = tgl_bayar
    ang.petugas_id = current_user.id

    pinjaman.sisa_tagihan = max(Decimal("0"), Decimal(pinjaman.sisa_tagihan) - angsuran_pokok_bunga)

    # Jika seluruh angsuran sudah lunas, ubah status pinjaman menjadi lunas otomatis
    belum_lunas = Angsuran.query.filter_by(pinjaman_id=pinjaman.id, status="belum_bayar").count()
    if belum_lunas == 0:
        pinjaman.status = "lunas"
        pinjaman.sisa_tagihan = Decimal("0")

    catat_audit(
        "BAYAR_ANGSURAN",
        "Angsuran",
        ang.id,
        f"Bayar {ang.kode_angsuran} total {format_rupiah(total_bayar)} (denda {format_rupiah(denda)})",
    )
    db.session.commit()

    flash(f"Pembayaran {ang.kode_angsuran} berhasil dicatat.", "success")
    return redirect(url_for("pinjaman.bukti_angsuran", angsuran_id=ang.id))


@pinjaman_bp.route("/angsuran/<int:angsuran_id>/bukti")
@login_required
def bukti_angsuran(angsuran_id: int):
    """Bukti pembayaran angsuran siap cetak."""
    ang = Angsuran.query.get_or_404(angsuran_id)
    return render_template("pinjaman/bukti_angsuran.html", ang=ang)
