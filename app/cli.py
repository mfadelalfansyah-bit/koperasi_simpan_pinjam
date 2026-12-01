import calendar
import os
import random
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

import click
from flask import Flask

from app.extensions import db
from app.models import Anggota, Angsuran, AuditLog, Pinjaman, Simpanan, User


def _add_months(start_date: date, months: int) -> date:
    """Tambah sejumlah bulan ke tanggal dengan aman (menangani akhir bulan)."""
    month = start_date.month - 1 + months
    year = start_date.year + month // 12
    month = month % 12 + 1
    day = min(start_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def register_cli(app: Flask) -> None:
    """Daftarkan perintah CLI kustom: create-admin dan seed-demo."""

    @app.cli.command("create-admin")
    def create_admin_cmd():
        """Buat akun admin awal dari environment variable (ADMIN_USERNAME, ADMIN_NAMA, ADMIN_PASSWORD)."""
        username = os.environ.get("ADMIN_USERNAME", "").strip()
        nama = os.environ.get("ADMIN_NAMA", "Administrator Koperasi").strip()
        password = os.environ.get("ADMIN_PASSWORD", "").strip()

        if not username or not password:
            raise click.ClickException(
                "ADMIN_USERNAME dan ADMIN_PASSWORD wajib diisi di environment variable / .env!"
            )

        existing = User.query.filter_by(username=username).first()
        if existing:
            click.echo(f"User '{username}' sudah ada. Tidak ada perubahan.")
            return

        admin = User(username=username, nama_lengkap=nama, role="admin", is_active=True)
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        click.echo(f"Akun admin '{username}' berhasil dibuat.")

    @app.cli.command("seed-demo")
    @click.option("--clear", is_flag=True, help="Hapus data demo (anggota, simpanan, pinjaman, petugas demo).")
    def seed_demo_cmd(clear: bool):
        """Isi data dummy (20 anggota, 50 transaksi simpanan, 10 pinjaman) terpisah dari admin asli."""
        if clear:
            Angsuran.query.delete()
            Pinjaman.query.delete()
            Simpanan.query.delete()
            Anggota.query.delete()
            AuditLog.query.delete()
            User.query.filter_by(username="petugas_demo").delete()
            db.session.commit()
            click.echo("Seluruh data demo berhasil dihapus (akun admin asli tetap aman).")
            return

        if Anggota.query.count() > 0:
            click.echo("Data anggota sudah ada. Gunakan 'flask seed-demo --clear' jika ingin reset.")
            return

        # Pastikan ada user petugas/admin untuk pencatat transaksi
        petugas = User.query.filter_by(username="petugas_demo").first()
        if not petugas:
            petugas = User(
                username="petugas_demo",
                nama_lengkap="Petugas Demo",
                role="petugas",
                is_active=True,
            )
            petugas.set_password(os.environ.get("DEMO_PETUGAS_PASSWORD", "DemoPetugas123!"))
            db.session.add(petugas)
            db.session.flush()

        approver = User.query.filter_by(role="admin").first() or petugas
        rng = random.Random(42)

        nama_daftar = [
            "Budi Santoso", "Siti Aminah", "Agus Pratama", "Dewi Lestari", "Rizky Hidayat",
            "Nurul Fadilah", "Hendra Wijaya", "Rina Kusuma", "Fajar Nugroho", "Putri Rahayu",
            "Eko Saputra", "Yuni Kartika", "Dimas Permana", "Lina Marlina", "Andi Setiawan",
            "Mega Sari", "Taufik Rahman", "Indah Permata", "Bayu Anggara", "Sri Wahyuni",
        ]

        anggota_list = []
        today = date.today()
        for idx, nama in enumerate(nama_daftar, start=1):
            a = Anggota(
                kode_anggota=f"KOP-{idx:03d}",
                nama=nama,
                nik=f"3201{idx:012d}",
                no_hp=f"0812{idx:08d}",
                alamat=f"Jl. Koperasi No. {idx}, Bandung",
                tanggal_daftar=today - timedelta(days=rng.randint(90, 365)),
                status="nonaktif" if idx == 20 else "aktif",
                saldo_pokok=Decimal("0"),
                saldo_wajib=Decimal("0"),
                saldo_sukarela=Decimal("0"),
            )
            db.session.add(a)
            anggota_list.append(a)
        db.session.flush()

        # 50 transaksi simpanan tersebar dalam 6 bulan terakhir
        jenis_pilihan = ["pokok", "wajib", "sukarela"]
        for t_idx in range(1, 51):
            a = anggota_list[(t_idx - 1) % 19]  # anggota aktif
            jenis = "pokok" if t_idx <= 19 else rng.choice(jenis_pilihan)
            tipe = "setor"
            nominal = Decimal(str(rng.choice([100000, 150000, 200000, 250000, 500000])))

            if jenis == "pokok":
                a.saldo_pokok += nominal
                saldo_setelah = a.saldo_pokok
            elif jenis == "wajib":
                a.saldo_wajib += nominal
                saldo_setelah = a.saldo_wajib
            else:
                if a.saldo_sukarela >= Decimal("200000") and t_idx % 7 == 0:
                    tipe = "tarik"
                    nominal = Decimal("100000")
                    a.saldo_sukarela -= nominal
                else:
                    a.saldo_sukarela += nominal
                saldo_setelah = a.saldo_sukarela

            hari_lalu = rng.randint(1, 175)
            created_at = datetime.now(timezone.utc) - timedelta(days=hari_lalu)
            trx = Simpanan(
                kode_transaksi=f"SMP-{t_idx:04d}",
                anggota_id=a.id,
                jenis=jenis,
                tipe=tipe,
                nominal=nominal,
                saldo_setelah=saldo_setelah,
                keterangan=f"{tipe.capitalize()} simpanan {jenis} (demo)",
                petugas_id=petugas.id,
                created_at=created_at,
            )
            db.session.add(trx)

        # 10 pinjaman dengan variasi status (pending, disetujui berjalan, menunggak, lunas)
        for p_idx in range(1, 11):
            a = anggota_list[p_idx - 1]
            pokok = Decimal(str(rng.choice([3000000, 5000000, 6000000, 10000000])))
            tenor = rng.choice([6, 10, 12])
            bunga_pct = Decimal("1.50")
            bunga_per_bulan = (pokok * bunga_pct / Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            total_bunga = bunga_per_bulan * tenor
            total_tagihan = pokok + total_bunga

            if p_idx <= 2:
                status = "pending"
                tgl_ajukan = today - timedelta(days=rng.randint(1, 5))
                tgl_setuju = None
            elif p_idx == 10:
                status = "lunas"
                tgl_ajukan = today - timedelta(days=210)
                tgl_setuju = tgl_ajukan + timedelta(days=2)
            else:
                status = "disetujui"
                tgl_ajukan = today - timedelta(days=rng.randint(45, 160))
                tgl_setuju = tgl_ajukan + timedelta(days=2)

            p = Pinjaman(
                kode_pinjaman=f"PJM-{p_idx:04d}",
                anggota_id=a.id,
                jumlah_pokok=pokok,
                tenor_bulan=tenor,
                bunga_persen_per_bulan=bunga_pct,
                total_bunga=total_bunga,
                total_tagihan=total_tagihan,
                sisa_tagihan=Decimal("0") if status == "lunas" else total_tagihan,
                status=status,
                tanggal_pengajuan=tgl_ajukan,
                tanggal_disetujui=tgl_setuju,
                disetujui_oleh=approver.id if tgl_setuju else None,
                catatan="Pinjaman modal usaha (demo)",
            )
            db.session.add(p)
            db.session.flush()

            if status in ("disetujui", "lunas"):
                pokok_bulanan = pokok // tenor
                sisa_pokok = pokok - (pokok_bulanan * tenor)
                sisa_tagihan = total_tagihan

                for ke in range(1, tenor + 1):
                    pokok_ke = pokok_bulanan + (sisa_pokok if ke == tenor else Decimal("0"))
                    jatuh_tempo = _add_months(tgl_setuju, ke)
                    sudah_lunas = (status == "lunas") or (jatuh_tempo < today - timedelta(days=15) and p_idx % 2 == 0)

                    if sudah_lunas:
                        bayar = pokok_ke + bunga_per_bulan
                        sisa_tagihan -= bayar
                        ang = Angsuran(
                            kode_angsuran=f"ANG-{p_idx:02d}-{ke:02d}",
                            pinjaman_id=p.id,
                            angsuran_ke=ke,
                            jatuh_tempo=jatuh_tempo,
                            pokok_tagihan=pokok_ke,
                            bunga_tagihan=bunga_per_bulan,
                            denda=Decimal("0"),
                            total_bayar=bayar,
                            status="lunas",
                            tanggal_bayar=jatuh_tempo,
                            petugas_id=petugas.id,
                        )
                    else:
                        ang = Angsuran(
                            kode_angsuran=f"ANG-{p_idx:02d}-{ke:02d}",
                            pinjaman_id=p.id,
                            angsuran_ke=ke,
                            jatuh_tempo=jatuh_tempo,
                            pokok_tagihan=pokok_ke,
                            bunga_tagihan=bunga_per_bulan,
                            denda=Decimal("0"),
                            total_bayar=Decimal("0"),
                            status="belum_bayar",
                        )
                    db.session.add(ang)
                p.sisa_tagihan = max(Decimal("0"), sisa_tagihan)

        db.session.commit()
        click.echo("Seed demo selesai: 20 anggota, 50 transaksi simpanan, dan 10 pinjaman berhasil dibuat.")
