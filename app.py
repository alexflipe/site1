import os
import json
from datetime import datetime
from flask import (
    Flask, render_template, request,
    redirect, url_for, flash, session
)
from dotenv import load_dotenv
from functools import wraps

# -----------------------------
# Inicialização do app
# -----------------------------
load_dotenv()
app = Flask(__name__)
app.secret_key = "CHAVE_SECRETA_TROCAR"
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")  # senha do .env

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")

HOME_FILE = os.path.join(DATA, "home.json")
NOTES_FILE = os.path.join(DATA, "notes.json")


# -----------------------------
# Funções auxiliares
# -----------------------------

def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def ensure_data_files():
    os.makedirs(DATA, exist_ok=True)

    if not os.path.exists(HOME_FILE):
        save_json(HOME_FILE, {
            "title": "Página Inicial",
            "subtitle": "Bem-vindo",
            "buttons": [
                {"id": 1, "label": "Notas", "url": "/notes"},
                {"id": 2, "label": "Google", "url": "https://google.com"}
            ]
        })

    if not os.path.exists(NOTES_FILE):
        save_json(NOTES_FILE, [])


def next_id(items):
    if not items:
        return 1
    return max(item["id"] for item in items) + 1


# Inicializa só 1 vez
@app.before_request
def init():
    if not hasattr(app, "initialized"):
        ensure_data_files()
        app.initialized = True


# -----------------------------
# Proteção por senha
# -----------------------------

def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


# -----------------------------
# Login e Logout
# -----------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        pwd = request.form.get("password", "")
        if pwd == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect(url_for("admin"))

        flash("Senha incorreta!", "error")
        return redirect(url_for("login"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.pop("admin", None)
    return redirect("/")


# -----------------------------
# Página inicial
# -----------------------------

@app.route("/")
def index():
    home = load_json(HOME_FILE, {})
    return render_template("index.html", home=home)


# -----------------------------
# NOTAS
# -----------------------------

@app.route("/notes", methods=["GET", "POST"])
@admin_required
def notes():
    notes_list = load_json(NOTES_FILE, [])

    if request.method == "POST":
        subject = request.form.get("subject", "").strip()
        text = request.form.get("text", "").strip()

        if not subject or not text:
            flash("Preencha todos os campos!", "error")
            return redirect(url_for("notes"))

        notes_list.append({
            "id": next_id(notes_list),
            "subject": subject,
            "text": text,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M")
        })

        save_json(NOTES_FILE, notes_list)
        flash("Nota criada!", "success")
        return redirect(url_for("notes"))

    notes_list = sorted(notes_list, key=lambda n: n["id"], reverse=True)
    return render_template("notes.html", notes=notes_list)


@app.route("/notes/<int:note_id>/edit", methods=["GET"])
@admin_required
def edit_note(note_id):
    notes_list = load_json(NOTES_FILE, [])
    note = next((n for n in notes_list if n["id"] == note_id), None)

    if not note:
        flash("Nota não encontrada!", "error")
        return redirect(url_for("notes"))

    return render_template("notes_edit.html", note=note)


@app.route("/notes/<int:note_id>/edit", methods=["POST"])
@admin_required
def update_note(note_id):
    notes_list = load_json(NOTES_FILE, [])
    note = next((n for n in notes_list if n["id"] == note_id), None)

    if not note:
        flash("Nota não encontrada!", "error")
        return redirect(url_for("notes"))

    note["subject"] = request.form.get("subject", "").strip()
    note["text"] = request.form.get("text", "").strip()

    save_json(NOTES_FILE, notes_list)
    flash("Nota atualizada!", "success")
    return redirect(url_for("notes"))


@app.route("/notes/<int:note_id>/delete", methods=["POST"])
@admin_required
def delete_note(note_id):
    notes_list = load_json(NOTES_FILE, [])
    notes_list = [n for n in notes_list if n["id"] != note_id]
    save_json(NOTES_FILE, notes_list)
    flash("Nota apagada!", "success")
    return redirect(url_for("notes"))


# -----------------------------
# ADMIN
# -----------------------------

@app.route("/admin")
@admin_required
def admin():
    home = load_json(HOME_FILE, {})
    return render_template("admin.html", home=home, mode=None)


@app.route("/admin/update_home", methods=["POST"])
@admin_required
def update_home():
    home = load_json(HOME_FILE, {})
    home["title"] = request.form.get("title", "").strip()
    home["subtitle"] = request.form.get("subtitle", "").strip()
    save_json(HOME_FILE, home)
    flash("Página inicial atualizada!", "success")
    return redirect(url_for("admin"))


@app.route("/admin/button/new", methods=["GET", "POST"])
@admin_required
def admin_button_new():
    home = load_json(HOME_FILE, {})

    if request.method == "POST":
        label = request.form.get("label", "").strip()
        url = request.form.get("url", "").strip()

        home["buttons"].append({
            "id": next_id(home["buttons"]),
            "label": label,
            "url": url
        })
        save_json(HOME_FILE, home)
        flash("Botão criado!", "success")
        return redirect(url_for("admin"))

    return render_template("admin.html", home=home, mode="new")


@app.route("/admin/button/<int:bid>/edit", methods=["GET", "POST"])
@admin_required
def admin_button_edit(bid):
    home = load_json(HOME_FILE, {})
    btn = next((b for b in home["buttons"] if b["id"] == bid), None)

    if not btn:
        flash("Botão não encontrado!", "error")
        return redirect(url_for("admin"))

    if request.method == "POST":
        btn["label"] = request.form.get("label", "").strip()
        btn["url"] = request.form.get("url", "").strip()
        save_json(HOME_FILE, home)
        flash("Botão atualizado!", "success")
        return redirect(url_for("admin"))

    return render_template("admin.html", home=home, editing_button=btn, mode="edit")


@app.route("/admin/button/<int:bid>/delete", methods=["POST"])
@admin_required
def admin_button_delete(bid):
    home = load_json(HOME_FILE, {})
    home["buttons"] = [b for b in home["buttons"] if b["id"] != bid]
    save_json(HOME_FILE, home)
    flash("Botão apagado!", "success")
    return redirect(url_for("admin"))


# -----------------------------
# RUN
# -----------------------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
