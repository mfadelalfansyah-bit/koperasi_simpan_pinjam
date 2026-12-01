from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db, limiter
from app.models import User
from app.utils import catat_audit

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    """Halaman login dengan proteksi CSRF dan rate limiting."""
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = User.query.filter_by(username=username).first()
        if not user or not user.check_password(password):
            flash("Username atau password salah.", "danger")
            return render_template("auth/login.html"), 401

        if not user.is_active:
            flash("Akun Anda sedang dinonaktifkan. Hubungi admin.", "warning")
            return render_template("auth/login.html"), 403

        login_user(user)
        catat_audit("LOGIN", "User", user.id, f"User '{user.username}' login.")
        db.session.commit()
        flash(f"Selamat datang, {user.nama_lengkap}!", "success")
        return redirect(url_for("dashboard.index"))

    return render_template("auth/login.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """Logout pengguna dan catat di audit log."""
    catat_audit("LOGOUT", "User", current_user.id, f"User '{current_user.username}' logout.")
    db.session.commit()
    logout_user()
    flash("Anda telah keluar dari sistem.", "info")
    return redirect(url_for("auth.login"))
