from datetime import datetime, timezone
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Anggota, Simpanan
from app.utils import catat_audit, format_rupiah, parse_rupiah_int

simpanan_bp = Blueprint("simpanan", __name__, url_prefix="/simpanan")


def _generate_kode_simpanan() -> str:
    last = Simpanan.query.order_by(Simpanan.id.desc()).first()
    next_num = (last.id + 1) if last else 1
    return f"SMP-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{next_num:04d}"


@simpanan_bp.route("/")
@login_required
def list_simpanan():
    """Daftar transaksi simpanan dengan filter jenis."""
    jenis = request.args.get("jenis", "").strip()
    query = Simpanan.query
    if jenis in ("pokok", "wajib", "sukarela"):
        query = query.filter(Simpanan.jenis == jenis)
    daftar = query.order_by(Simpanan.created_at.desc()).limit(100).all()
    return render_template("simpanan/list.html", daftar=daftar, jenis=jenis)


@simpanan_bp.route("/transaksi", methods=["GET", "POST"])
@login_required
def transaksi():
    """Catat setoran atau penarikan simpanan (Pokok, Wajib, Sukarela)."""
    anggota_aktif = Anggota.query.filter_by(status="aktif").order_by(Anggota.nama.asc()).all()

    if request.method == "POST":
        anggota_id = request.form.get("anggota_id", type=int)
        jenis = request.form.get("jenis", "").strip()
        tipe = request.form.get("tipe", "").strip()
        keterangan = request.form.get("keterangan", "").strip()

        anggota = Anggota.query.get(anggota_id) if anggota_id else None
        if not anggota or anggota.status != "aktif":
            flash("Pilih anggota aktif yang valid.", "danger")
            return render_template("simpanan/form.html", anggota_list=anggota_aktif)

        if jenis not in ("pokok", "wajib", "sukarela") or tipe not in ("setor", "tarik"):
            flash("Jenis atau tipe transaksi tidak valid.", "danger")
            return render_template("simpanan/form.html", anggota_list=anggota_aktif)

        try:
            nominal = parse_rupiah_int(request.form.get("nominal", "0"))
            if nominal <= Decimal("0"):
                raise ValueError("Nominal harus lebih dari Rp 0.")
        except ValueError as err:
            flash(str(err), "danger")
            return render_template("simpanan/form.html", anggota_list=anggota_aktif)

        saldo_kolom = f"saldo_{jenis}"
        saldo_sekarang = Decimal(getattr(anggota, saldo_kolom) or 0)

        if tipe == "tarik":
            if nominal > saldo_sekarang:
                flash(
                    f"Penarikan ditolak: saldo simpanan {jenis} hanya {format_rupiah(saldo_sekarang)}.",
                    "danger",
                )
                return render_template("simpanan/form.html", anggota_list=anggota_aktif)
            saldo_baru = saldo_sekarang - nominal
        else:
            saldo_baru = saldo_sekarang + nominal

        setattr(anggota, saldo_kolom, saldo_baru)

        trx = Simpanan(
            kode_transaksi=_generate_kode_simpanan(),
            anggota_id=anggota.id,
            jenis=jenis,
            tipe=tipe,
            nominal=nominal,
            saldo_setelah=saldo_baru,
            keterangan=keterangan,
            petugas_id=current_user.id,
        )
        db.session.add(trx)
        db.session.flush()
        catat_audit(
            "TRANSAKSI_SIMPANAN",
            "Simpanan",
            trx.id,
            f"{tipe.upper()} {jenis} {format_rupiah(nominal)} untuk {anggota.kode_anggota}",
        )
        db.session.commit()

        flash(f"Transaksi {trx.kode_transaksi} berhasil dicatat.", "success")
        return redirect(url_for("simpanan.bukti", simpanan_id=trx.id))

    return render_template("simpanan/form.html", anggota_list=anggota_aktif)


@simpanan_bp.route("/<int:simpanan_id>/bukti")
@login_required
def bukti(simpanan_id: int):
    """Halaman bukti transaksi simpanan yang siap dicetak."""
    trx = Simpanan.query.get_or_404(simpanan_id)
    return render_template("simpanan/bukti.html", trx=trx)
