from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy import or_

from app.extensions import db
from app.models import Anggota, Pinjaman, Simpanan
from app.utils import catat_audit

anggota_bp = Blueprint("anggota", __name__, url_prefix="/anggota")


def _generate_kode_anggota() -> str:
    last = Anggota.query.order_by(Anggota.id.desc()).first()
    next_num = (last.id + 1) if last else 1
    return f"KOP-{next_num:03d}"


@anggota_bp.route("/")
@login_required
def list_anggota():
    """Daftar anggota dengan fitur pencarian dan filter status."""
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()

    query = Anggota.query
    if q:
        like_q = f"%{q}%"
        query = query.filter(
            or_(Anggota.nama.ilike(like_q), Anggota.kode_anggota.ilike(like_q), Anggota.nik.ilike(like_q))
        )
    if status in ("aktif", "nonaktif"):
        query = query.filter(Anggota.status == status)

    daftar = query.order_by(Anggota.id.desc()).all()
    return render_template("anggota/list.html", daftar=daftar, q=q, status=status)


@anggota_bp.route("/tambah", methods=["GET", "POST"])
@login_required
def tambah():
    """Tambah anggota baru dengan validasi server."""
    if request.method == "POST":
        nama = request.form.get("nama", "").strip()
        nik = request.form.get("nik", "").strip()
        no_hp = request.form.get("no_hp", "").strip()
        alamat = request.form.get("alamat", "").strip()

        if not nama or not nik or not no_hp or not alamat:
            flash("Semua kolom wajib diisi.", "danger")
            return render_template("anggota/form.html", anggota=None)

        if not nik.isdigit() or len(nik) < 8:
            flash("NIK harus berupa angka minimal 8 digit.", "danger")
            return render_template("anggota/form.html", anggota=None)

        if Anggota.query.filter_by(nik=nik).first():
            flash("NIK sudah terdaftar pada anggota lain.", "danger")
            return render_template("anggota/form.html", anggota=None)

        anggota = Anggota(
            kode_anggota=_generate_kode_anggota(),
            nama=nama,
            nik=nik,
            no_hp=no_hp,
            alamat=alamat,
            tanggal_daftar=date.today(),
            status="aktif",
        )
        db.session.add(anggota)
        db.session.flush()
        catat_audit("CREATE_ANGGOTA", "Anggota", anggota.id, f"Tambah anggota {anggota.kode_anggota} - {anggota.nama}")
        db.session.commit()

        flash(f"Anggota {anggota.nama} ({anggota.kode_anggota}) berhasil ditambahkan.", "success")
        return redirect(url_for("anggota.list_anggota"))

    return render_template("anggota/form.html", anggota=None)


@anggota_bp.route("/<int:anggota_id>/ubah", methods=["GET", "POST"])
@login_required
def ubah(anggota_id: int):
    """Ubah data anggota."""
    anggota = Anggota.query.get_or_404(anggota_id)

    if request.method == "POST":
        nama = request.form.get("nama", "").strip()
        nik = request.form.get("nik", "").strip()
        no_hp = request.form.get("no_hp", "").strip()
        alamat = request.form.get("alamat", "").strip()

        if not nama or not nik or not no_hp or not alamat:
            flash("Semua kolom wajib diisi.", "danger")
            return render_template("anggota/form.html", anggota=anggota)

        duplikat = Anggota.query.filter(Anggota.nik == nik, Anggota.id != anggota.id).first()
        if duplikat:
            flash("NIK sudah digunakan anggota lain.", "danger")
            return render_template("anggota/form.html", anggota=anggota)

        anggota.nama = nama
        anggota.nik = nik
        anggota.no_hp = no_hp
        anggota.alamat = alamat
        catat_audit("UPDATE_ANGGOTA", "Anggota", anggota.id, f"Ubah data anggota {anggota.kode_anggota}")
        db.session.commit()

        flash("Data anggota berhasil diperbarui.", "success")
        return redirect(url_for("anggota.detail", anggota_id=anggota.id))

    return render_template("anggota/form.html", anggota=anggota)


@anggota_bp.route("/<int:anggota_id>/toggle-status", methods=["POST"])
@login_required
def toggle_status(anggota_id: int):
    """Aktifkan atau nonaktifkan status anggota."""
    anggota = Anggota.query.get_or_404(anggota_id)
    anggota.status = "nonaktif" if anggota.status == "aktif" else "aktif"
    catat_audit("TOGGLE_STATUS_ANGGOTA", "Anggota", anggota.id, f"Status diubah menjadi {anggota.status}")
    db.session.commit()
    flash(f"Status anggota {anggota.nama} diubah menjadi {anggota.status}.", "info")
    return redirect(url_for("anggota.list_anggota"))


@anggota_bp.route("/<int:anggota_id>")
@login_required
def detail(anggota_id: int):
    """Detail anggota beserta riwayat transaksi simpanan dan pinjaman."""
    anggota = Anggota.query.get_or_404(anggota_id)
    riwayat_simpanan = anggota.simpanan_list.order_by(Simpanan.created_at.desc()).all()
    riwayat_pinjaman = anggota.pinjaman_list.order_by(Pinjaman.id.desc()).all()
    return render_template(
        "anggota/detail.html",
        anggota=anggota,
        riwayat_simpanan=riwayat_simpanan,
        riwayat_pinjaman=riwayat_pinjaman,
    )
