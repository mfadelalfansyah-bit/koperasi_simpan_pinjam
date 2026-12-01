import os
import unittest
from decimal import Decimal

os.environ["FLASK_ENV"] = "development"
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app import create_app
from app.extensions import db
from app.models import Anggota, Angsuran, AuditLog, Pinjaman, Simpanan, User


class TestConfig:
    TESTING = True
    IS_PROD = False
    DEBUG = False
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False


class KoperasiFlowTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        admin = User(username="admin_test", nama_lengkap="Admin Test", role="admin", is_active=True)
        admin.set_password("SecretAdmin123!")
        db.session.add(admin)
        db.session.commit()

        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_alur_utama_koperasi(self):
        # 1. Login admin
        res = self.client.post("/login", data={"username": "admin_test", "password": "SecretAdmin123!"}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Dashboard Koperasi", res.data)

        # 2. Tambah anggota
        res = self.client.post("/anggota/tambah", data={
            "nama": "Siti Rahma",
            "nik": "3201010101010001",
            "no_hp": "081234567890",
            "alamat": "Jl. Merdeka No. 10",
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        anggota = Anggota.query.filter_by(nik="3201010101010001").first()
        self.assertIsNotNone(anggota)

        # 3. Setor simpanan sukarela Rp 500.000
        res = self.client.post("/simpanan/transaksi", data={
            "anggota_id": anggota.id,
            "jenis": "sukarela",
            "tipe": "setor",
            "nominal": "500000",
            "keterangan": "Setoran awal",
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        db.session.refresh(anggota)
        self.assertEqual(anggota.saldo_sukarela, Decimal("500000"))

        # 4. Tarik melebihi saldo harus ditolak
        res = self.client.post("/simpanan/transaksi", data={
            "anggota_id": anggota.id,
            "jenis": "sukarela",
            "tipe": "tarik",
            "nominal": "900000",
            "keterangan": "Tarik berlebih",
        }, follow_redirects=True)
        self.assertIn(b"Penarikan ditolak", res.data)
        db.session.refresh(anggota)
        self.assertEqual(anggota.saldo_sukarela, Decimal("500000"))

        # 5. Ajukan pinjaman Rp 1.200.000 tenor 2 bulan bunga 1.5%
        res = self.client.post("/pinjaman/ajukan", data={
            "anggota_id": anggota.id,
            "jumlah_pokok": "1200000",
            "tenor_bulan": "2",
            "bunga_persen": "1.5",
            "catatan": "Modal warung",
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        pinjaman = Pinjaman.query.filter_by(anggota_id=anggota.id).first()
        self.assertIsNotNone(pinjaman)
        self.assertEqual(pinjaman.status, "pending")

        # 6. Setujui pinjaman -> generate 2 jadwal angsuran
        res = self.client.post(f"/pinjaman/{pinjaman.id}/setujui", follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        db.session.refresh(pinjaman)
        self.assertEqual(pinjaman.status, "disetujui")
        self.assertEqual(len(pinjaman.angsuran_list), 2)

        # 7. Bayar semua angsuran -> pinjaman otomatis lunas
        for ang in pinjaman.angsuran_list:
            res = self.client.post(f"/pinjaman/angsuran/{ang.id}/bayar", follow_redirects=True)
            self.assertEqual(res.status_code, 200)

        db.session.refresh(pinjaman)
        self.assertEqual(pinjaman.status, "lunas")
        self.assertEqual(pinjaman.sisa_tagihan, Decimal("0"))

        # 8. Cek dashboard, export CSV, dan audit log
        self.assertEqual(self.client.get("/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/laporan/export/simpanan.csv").status_code, 200)
        self.assertEqual(self.client.get("/audit-log").status_code, 200)
        self.assertGreater(AuditLog.query.count(), 0)


if __name__ == "__main__":
    unittest.main()
