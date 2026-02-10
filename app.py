import os
import json
from datetime import datetime
from urllib import request as urllib_request
from urllib import error as urllib_error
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
PROXMOX_TARGETS_FILE = os.path.join(DATA, "proxmox_targets.json")


# -----------------------------
# Funções auxiliares
# -----------------------------

def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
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

    if not os.path.exists(PROXMOX_TARGETS_FILE):
        save_json(PROXMOX_TARGETS_FILE, [])


def next_id(items):
    if not items:
        return 1
    return max(item["id"] for item in items) + 1


def proxmox_request(method, endpoint):
    api_url = os.getenv("PROXMOX_API_URL", "").strip().rstrip("/")
    api_token = os.getenv("PROXMOX_API_TOKEN", "").strip()
    verify_ssl = os.getenv("PROXMOX_VERIFY_SSL", "true").strip().lower() != "false"

    if not api_url or not api_token:
        return None, "Defina PROXMOX_API_URL e PROXMOX_API_TOKEN no .env."

    full_url = f"{api_url}{endpoint}"
    req = urllib_request.Request(full_url, method=method)
    req.add_header("Authorization", f"PVEAPIToken={api_token}")
    req.add_header("Accept", "application/json")

    context = None
    if not verify_ssl and full_url.startswith("https://"):
        import ssl
        context = ssl._create_unverified_context()

    try:
        with urllib_request.urlopen(req, context=context, timeout=10) as response:
            raw = response.read().decode("utf-8")
            payload = json.loads(raw) if raw else {}
            return payload.get("data"), None
    except urllib_error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        return None, f"Erro HTTP {exc.code}: {detail or exc.reason}"
    except Exception as exc:
        return None, f"Falha na comunicação com Proxmox: {exc}"


def normalize_target(target):
    return {
        "id": target.get("id"),
        "name": target.get("name", "Sem nome"),
        "node": target.get("node", ""),
        "type": target.get("type", "qemu"),
        "vmid": int(target.get("vmid", 0)),
        "status": "desconhecido"
    }


def list_proxmox_targets_with_status():
    targets = load_json(PROXMOX_TARGETS_FILE, [])
    normalized = [normalize_target(t) for t in targets if t.get("node") and t.get("vmid")]

    errors = []
    for target in normalized:
        endpoint = f"/nodes/{target['node']}/{target['type']}/{target['vmid']}/status/current"
        data, err = proxmox_request("GET", endpoint)
        if err:
            target["status"] = "erro"
            errors.append(f"{target['name']}: {err}")
        else:
            target["status"] = data.get("status", "desconhecido")

    return normalized, errors


def do_power_action(target, action):
    endpoint = f"/nodes/{target['node']}/{target['type']}/{target['vmid']}/status/{action}"
    _, err = proxmox_request("POST", endpoint)
    return err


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
    proxmox_targets, errors = list_proxmox_targets_with_status()
    if errors:
        flash(" | ".join(errors), "error")
    return render_template("admin.html", home=home, mode=None, proxmox_targets=proxmox_targets)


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

    proxmox_targets, _ = list_proxmox_targets_with_status()
    return render_template("admin.html", home=home, mode="new", proxmox_targets=proxmox_targets)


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

    proxmox_targets, _ = list_proxmox_targets_with_status()
    return render_template("admin.html", home=home, editing_button=btn, mode="edit", proxmox_targets=proxmox_targets)


@app.route("/admin/button/<int:bid>/delete", methods=["POST"])
@admin_required
def admin_button_delete(bid):
    home = load_json(HOME_FILE, {})
    home["buttons"] = [b for b in home["buttons"] if b["id"] != bid]
    save_json(HOME_FILE, home)
    flash("Botão apagado!", "success")
    return redirect(url_for("admin"))


@app.route("/admin/proxmox/new", methods=["POST"])
@admin_required
def admin_proxmox_new():
    targets = load_json(PROXMOX_TARGETS_FILE, [])

    name = request.form.get("name", "").strip() or "Recurso"
    node = request.form.get("node", "").strip()
    resource_type = request.form.get("type", "qemu").strip().lower()
    vmid_raw = request.form.get("vmid", "").strip()

    if not node or not vmid_raw.isdigit() or resource_type not in {"qemu", "lxc"}:
        flash("Preencha Node, Tipo (qemu/lxc) e VMID corretamente.", "error")
        return redirect(url_for("admin"))

    targets.append({
        "id": next_id(targets),
        "name": name,
        "node": node,
        "type": resource_type,
        "vmid": int(vmid_raw)
    })
    save_json(PROXMOX_TARGETS_FILE, targets)
    flash("Recurso Proxmox adicionado!", "success")
    return redirect(url_for("admin"))


@app.route("/admin/proxmox/<int:target_id>/delete", methods=["POST"])
@admin_required
def admin_proxmox_delete(target_id):
    targets = load_json(PROXMOX_TARGETS_FILE, [])
    targets = [t for t in targets if t.get("id") != target_id]
    save_json(PROXMOX_TARGETS_FILE, targets)
    flash("Recurso removido!", "success")
    return redirect(url_for("admin"))


@app.route("/admin/proxmox/<int:target_id>/<string:action>", methods=["POST"])
@admin_required
def admin_proxmox_action(target_id, action):
    if action not in {"start", "stop"}:
        flash("Ação inválida.", "error")
        return redirect(url_for("admin"))

    targets = load_json(PROXMOX_TARGETS_FILE, [])
    target = next((t for t in targets if t.get("id") == target_id), None)

    if not target:
        flash("Recurso não encontrado.", "error")
        return redirect(url_for("admin"))

    err = do_power_action(target, action)
    if err:
        flash(f"Falha ao executar {action} em {target.get('name', 'recurso')}: {err}", "error")
    else:
        action_label = "ligar" if action == "start" else "desligar"
        flash(f"Comando para {action_label} '{target.get('name', 'recurso')}' enviado!", "success")

    return redirect(url_for("admin"))


# -----------------------------
# RUN
# -----------------------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
