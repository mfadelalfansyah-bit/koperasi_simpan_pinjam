from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, redirect, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import Config
from app.extensions import csrf, db, limiter, login_manager, migrate
from app.utils import format_rupiah


def create_app(config_class=Config) -> Flask:
    """Application factory untuk Koperasi Simpan Pinjam."""
    load_dotenv()

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    # Pastikan folder instance ada hanya untuk SQLite lokal (Vercel filesystem bersifat read-only)
    if not app.config.get("IS_PROD"):
        try:
            Path(app.instance_path).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

    # Hormati header X-Forwarded-Proto dari reverse proxy (Render/Nginx)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    # Inisialisasi ekstensi
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    # Paksa HTTPS di produksi
    @app.before_request
    def enforce_https_in_prod():
        if app.config.get("IS_PROD") and not request.is_secure:
            url = request.url.replace("http://", "https://", 1)
            return redirect(url, code=301)

    # Filter Jinja2 untuk format uang Rupiah
    app.jinja_env.filters["rupiah"] = format_rupiah

    # Registrasi model agar terdeteksi oleh Flask-Migrate
    from app import models  # noqa: F401

    # Registrasi Blueprint per modul
    from app.blueprints.auth import auth_bp
    from app.blueprints.dashboard import dashboard_bp
    from app.blueprints.anggota import anggota_bp
    from app.blueprints.simpanan import simpanan_bp
    from app.blueprints.pinjaman import pinjaman_bp
    from app.blueprints.laporan import laporan_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(anggota_bp)
    app.register_blueprint(simpanan_bp)
    app.register_blueprint(pinjaman_bp)
    app.register_blueprint(laporan_bp)

    # Halaman error rapi tanpa membocorkan detail teknis
    @app.errorhandler(403)
    def forbidden_error(_error):
        return render_template("errors/error.html", code=403, title="Akses Ditolak",
                               message="Anda tidak memiliki izin untuk mengakses halaman atau aksi ini."), 403

    @app.errorhandler(404)
    def not_found_error(_error):
        return render_template("errors/error.html", code=404, title="Halaman Tidak Ditemukan",
                               message="Halaman yang Anda cari tidak tersedia atau telah dipindahkan."), 404

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        return render_template("errors/error.html", code=500, title="Kesalahan Server",
                               message="Terjadi kesalahan internal pada sistem. Silakan coba beberapa saat lagi."), 500

    # Registrasi perintah CLI
    from app.cli import register_cli
    register_cli(app)

    return app
