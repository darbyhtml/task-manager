from datetime import date, datetime
from html import escape

from flask import Flask, request, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    login_required,
    logout_user,
    current_user,
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = "change-me-before-production-use-f8a3b7c1d9e2"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///database.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"


# ─── Models ───────────────────────────────────────────────────────────────────

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)


class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True, default="")
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True, default="")
    status = db.Column(db.String(50), default="new")
    priority = db.Column(db.String(20), nullable=False, default="medium")
    due_date = db.Column(db.Date, nullable=True)
    assignee_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    project_id = db.Column(db.Integer, db.ForeignKey("project.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class TaskComment(db.Model):
    """Комментарий к задаче."""
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey("task.id"), nullable=False)
    author_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class ProjectMember(db.Model):
    """Участник проекта: связь project — user с ролью owner/member."""
    __tablename__ = "project_member"
    __table_args__ = (db.UniqueConstraint("project_id", "user_id", name="uq_project_user"),)

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("project.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="member")


class ActivityLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("project.id"), nullable=False)
    actor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    action = db.Column(db.String(50), nullable=False)
    entity_type = db.Column(db.String(50), nullable=False)
    entity_id = db.Column(db.Integer, nullable=False)
    details = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# ─── Helpers ──────────────────────────────────────────────────────────────────

def require_project_owner(project_id: int):
    project = db.session.get(Project, project_id)
    if not project or project.owner_id != current_user.id:
        return None
    return project


def require_project_member(project_id: int):
    project = db.session.get(Project, project_id)
    if not project:
        return None
    if project.owner_id == current_user.id:
        return project
    if ProjectMember.query.filter_by(project_id=project_id, user_id=current_user.id).first():
        return project
    return None


def get_project_members(project_id: int):
    project = db.session.get(Project, project_id)
    if not project:
        return []
    users = []
    owner = db.session.get(User, project.owner_id)
    if owner:
        users.append(owner)
    for pm in ProjectMember.query.filter_by(project_id=project_id, role="member").all():
        u = db.session.get(User, pm.user_id)
        if u and u not in users:
            users.append(u)
    return users


def log_event(project_id: int, action: str, entity_type: str, entity_id: int, details: str | None = None):
    entry = ActivityLog(
        project_id=project_id,
        actor_id=current_user.id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
    )
    db.session.add(entry)


def display_name(email: str) -> str:
    """Читаемое имя из email для UI."""
    name = email.split("@")[0].replace(".", " ").replace("_", " ")
    return name.title()


def avatar_letter(email: str) -> str:
    return email[0].upper() if email else "?"


def _user_project_ids():
    """ID всех проектов текущего пользователя (владелец + участник)."""
    owned = [p.id for p in Project.query.filter_by(owner_id=current_user.id).all()]
    member = [pm.project_id for pm in ProjectMember.query.filter_by(user_id=current_user.id).all()]
    return list(set(owned) | set(member))


# ─── UI / CSS ─────────────────────────────────────────────────────────────────

_BI = "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.css"
_GF = "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap"

_CSS = """<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:'Inter',sans-serif;background:#f8fafc;color:#1e293b;min-height:100vh}
a{text-decoration:none;color:inherit}
button{font-family:'Inter',sans-serif}

/* ── Layout ── */
.app{display:flex;min-height:100vh}
.sidebar{width:256px;background:#1e293b;min-height:100vh;position:fixed;left:0;top:0;display:flex;flex-direction:column;z-index:100}
.main{margin-left:256px;flex:1;padding:36px 40px;min-height:100vh}

/* ── Sidebar ── */
.sb-brand{padding:24px 20px 18px;border-bottom:1px solid rgba(255,255,255,.07)}
.sb-brand h1{font-size:16px;font-weight:600;color:#e2e8f0;line-height:1.1}
.sb-nav{flex:1;padding:18px 10px}
.sb-section{font-size:9.5px;font-weight:700;text-transform:uppercase;letter-spacing:1.2px;color:#334155;padding:14px 12px 6px}
.sb-nav a{display:flex;align-items:center;gap:10px;padding:10px 14px;border-radius:10px;color:#94a3b8;font-size:13.5px;font-weight:500;margin-bottom:2px;transition:background .15s,color .15s}
.sb-nav a i{font-size:16px;width:18px;text-align:center;flex-shrink:0}
.sb-nav a:hover{background:rgba(37,99,235,.18);color:#d4ccff}
.sb-nav a.active{background:rgba(37,99,235,.28);color:#fff}
.sb-footer{padding:14px 10px;border-top:1px solid rgba(255,255,255,.07)}
.sb-user{display:flex;align-items:center;gap:10px;padding:10px 12px;border-radius:10px}
.sb-av{width:34px;height:34px;border-radius:50%;background:linear-gradient(135deg,#2563eb,#1e40af);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:14px;flex-shrink:0}
.sb-user-info{flex:1;min-width:0}
.sb-name{font-size:13px;color:#e2e8f0;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sb-email{font-size:11px;color:#475569;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sb-logout{color:#334155;font-size:17px;transition:color .2s;flex-shrink:0}
.sb-logout:hover{color:#ef4444}

/* ── Page header ── */
.ph{display:flex;align-items:flex-start;justify-content:space-between;flex-wrap:wrap;gap:12px;margin-bottom:28px}
.ph h2{font-size:24px;font-weight:700;color:#1e293b}
.ph p{color:#64748b;font-size:13.5px;margin-top:4px}
.back-link{display:inline-flex;align-items:center;gap:5px;color:#2563eb;font-size:13px;font-weight:500;margin-bottom:16px}
.back-link:hover{text-decoration:underline}

/* ── Stat cards ── */
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin-bottom:28px}
.stat{background:#fff;border-radius:14px;padding:22px;border:1px solid #dbeafe;display:flex;align-items:center;gap:16px}
.stat-ic{width:50px;height:50px;border-radius:13px;display:flex;align-items:center;justify-content:center;font-size:22px;flex-shrink:0}
.ic-purple{background:#dbeafe;color:#2563eb}
.ic-amber{background:#fef3c7;color:#d97706}
.ic-red{background:#fee2e2;color:#dc2626}
.ic-green{background:#d1fae5;color:#059669}
.stat-val{font-size:30px;font-weight:800;color:#1e293b;line-height:1}
.stat-lbl{font-size:12px;color:#64748b;margin-top:4px}

/* ── Cards ── */
.card{background:#fff;border-radius:14px;border:1px solid #dbeafe;overflow:hidden;margin-bottom:20px}
.card-hd{padding:16px 22px;border-bottom:1px solid #f8fafc;display:flex;align-items:center;justify-content:space-between}
.card-hd h3{font-size:15px;font-weight:600;color:#1e293b;display:flex;align-items:center;gap:8px}
.card-body{padding:22px}

/* ── Project grid ── */
.proj-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:16px}
.proj-card{background:#fff;border-radius:14px;border:1px solid #dbeafe;overflow:hidden;display:flex;flex-direction:column;transition:transform .2s,box-shadow .2s;cursor:pointer}
.proj-card:hover{transform:translateY(-3px);box-shadow:0 12px 35px rgba(37,99,235,.14)}
.proj-top{padding:22px;position:relative;overflow:hidden}
.proj-top::before{content:'';position:absolute;right:-24px;bottom:-24px;width:90px;height:90px;border-radius:50%;background:rgba(255,255,255,.09)}
.proj-top::after{content:'';position:absolute;right:20px;top:-30px;width:60px;height:60px;border-radius:50%;background:rgba(255,255,255,.06)}
.proj-top h3{color:#fff;font-size:16px;font-weight:600;margin-bottom:5px;position:relative;z-index:1}
.proj-top p{color:rgba(255,255,255,.65);font-size:12px;position:relative;z-index:1;line-height:1.4;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.proj-body{padding:14px 18px;flex:1}
.proj-meta{display:flex;gap:14px;color:#64748b;font-size:12px}
.proj-meta span{display:flex;align-items:center;gap:4px}
.proj-foot{padding:12px 18px;border-top:1px solid #f8fafc;display:flex;align-items:center;gap:8px}
.color-0{background:#1e40af}

/* ── Badges ── */
.badge{display:inline-flex;align-items:center;gap:4px;padding:3px 10px;border-radius:20px;font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.3px}
.badge-new{background:#f1f5f9;color:#64748b}
.badge-in_progress{background:#fef3c7;color:#b45309}
.badge-done{background:#d1fae5;color:#059669}
.badge-low{background:#e0f2fe;color:#0284c7}
.badge-medium{background:#fef3c7;color:#b45309}
.badge-high{background:#fee2e2;color:#dc2626}
.badge-owner{background:#dbeafe;color:#2563eb}
.badge-member{background:#f1f5f9;color:#64748b}

/* ── Buttons ── */
.btn{display:inline-flex;align-items:center;gap:6px;padding:9px 18px;border-radius:9px;font-size:13px;font-weight:500;border:none;cursor:pointer;transition:all .18s;line-height:1;white-space:nowrap}
.btn i{font-size:14px}
.btn-primary{background:#2563eb;color:#fff}
.btn-primary:hover{background:#1d4ed8;color:#fff}
.btn-secondary{background:#fff;color:#475569;border:1.5px solid #e2e8f0}
.btn-secondary:hover{background:#f8fafc;border-color:#93c5fd;color:#1e293b}
.btn-danger{background:#fef2f2;color:#dc2626;border:1.5px solid #fecaca}
.btn-danger:hover{background:#fee2e2}
.btn-success{background:#ecfdf5;color:#059669;border:1.5px solid #a7f3d0}
.btn-success:hover{background:#d1fae5}
.btn-warning{background:#fffbeb;color:#d97706;border:1.5px solid #fde68a}
.btn-warning:hover{background:#fef3c7}
.btn-ghost{background:transparent;color:#2563eb;border:1.5px solid #dbeafe}
.btn-ghost:hover{background:#f8fafc}
.btn-sm{padding:5px 12px;font-size:12px;border-radius:7px}
.btn-xs{padding:3px 9px;font-size:11px;border-radius:6px}

/* ── Kanban ── */
.kanban{display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px;margin-top:4px}
.k-col{background:#f1f5f9;border-radius:12px;padding:14px;min-height:160px}
.k-col-hd{display:flex;align-items:center;justify-content:space-between;margin-bottom:14px}
.k-col-title{display:flex;align-items:center;gap:7px;font-size:11.5px;font-weight:700;text-transform:uppercase;letter-spacing:.7px;color:#64748b}
.k-dot{width:8px;height:8px;border-radius:50%;flex-shrink:0}
.dot-new{background:#94a3b8}
.dot-in_progress{background:#f59e0b}
.dot-done{background:#10b981}
.k-count{background:rgba(0,0,0,.07);border-radius:20px;padding:2px 9px;font-size:11px;font-weight:600;color:#64748b}
.k-empty{text-align:center;padding:24px 12px;color:#93c5fd;font-size:12px}

/* ── Task cards ── */
.task-card{background:#fff;border-radius:10px;padding:14px;margin-bottom:9px;border:1px solid #dbeafe;cursor:pointer;transition:box-shadow .18s,transform .15s;position:relative}
.task-card:hover{box-shadow:0 4px 20px rgba(37,99,235,.13);transform:translateY(-1px)}
.task-card-title{font-weight:600;font-size:13.5px;color:#1e293b;margin-bottom:9px;line-height:1.4}
.task-card-meta{display:flex;gap:5px;flex-wrap:wrap;align-items:center;margin-bottom:10px}
.task-card-foot{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap}
.task-card-foot form{margin:0}
.assignee-chip{display:inline-flex;align-items:center;gap:5px;background:#f8fafc;color:#2563eb;padding:3px 9px;border-radius:20px;font-size:11px;font-weight:500;border:1px solid #dbeafe}
.assignee-chip .cav{width:16px;height:16px;border-radius:50%;background:#2563eb;color:#fff;display:inline-flex;align-items:center;justify-content:center;font-size:9px;font-weight:700;flex-shrink:0}
.deadline-chip{display:inline-flex;align-items:center;gap:4px;color:#64748b;font-size:11px}
.overdue-chip{background:#fee2e2;color:#dc2626;padding:2px 7px;border-radius:20px;font-size:10px;font-weight:700;display:inline-flex;align-items:center;gap:3px}

/* ── Forms ── */
.form-card{background:#fff;border-radius:14px;padding:30px;border:1px solid #dbeafe;max-width:540px}
.form-group{margin-bottom:18px}
.form-label{display:block;font-size:13px;font-weight:500;color:#374151;margin-bottom:7px}
.form-control{width:100%;padding:10px 14px;border:1.5px solid #e5e7eb;border-radius:9px;font-size:14px;color:#1e293b;transition:border-color .2s,box-shadow .2s;outline:none;font-family:'Inter',sans-serif;background:#fff}
.form-control:focus{border-color:#2563eb;box-shadow:0 0 0 3px rgba(37,99,235,.1)}
select.form-control option{background:#fff;color:#1e293b}
textarea.form-control{resize:vertical;min-height:80px}
.form-row{display:grid;grid-template-columns:1fr 1fr;gap:16px}

/* ── Auth ── */
.auth-wrap{min-height:100vh;display:flex;align-items:center;justify-content:center;background:#f1f5f9;padding:20px}
.auth-card{background:#fff;border-radius:12px;padding:36px;width:100%;max-width:400px;box-shadow:0 4px 16px rgba(0,0,0,.1);border:1px solid #e2e8f0}
.auth-logo{text-align:center;margin-bottom:28px}
.auth-logo h1{font-size:20px;font-weight:700;color:#1e293b}
.auth-logo p{color:#64748b;font-size:13px;margin-top:5px}
.auth-link{display:block;text-align:center;color:#2563eb;font-size:13px;font-weight:500;margin-top:18px}
.auth-link:hover{text-decoration:underline}

/* ── Alerts ── */
.alert{padding:11px 16px;border-radius:9px;margin-bottom:16px;font-size:13.5px;display:flex;align-items:center;gap:9px}
.alert-warning{background:#fffbeb;color:#92400e;border:1px solid #fde68a}
.alert-danger{background:#fef2f2;color:#991b1b;border:1px solid #fecaca}
.alert-info{background:#f0f9ff;color:#075985;border:1px solid #bae6fd}

/* ── Task detail ── */
.task-hd{background:#fff;border-radius:14px;padding:28px;border:1px solid #dbeafe;margin-bottom:20px}
.task-hd-title{font-size:22px;font-weight:700;color:#1e293b;margin-bottom:16px;display:flex;align-items:flex-start;gap:10px;flex-wrap:wrap;line-height:1.3}
.task-meta-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:16px;padding-top:16px;border-top:1px solid #f8fafc}
.meta-lbl{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.7px;color:#94a3b8;margin-bottom:6px}
.meta-val{font-size:14px;font-weight:500;color:#1e293b}
.task-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:20px;padding-top:16px;border-top:1px solid #f8fafc}
.task-desc-block{background:#f1f5f9;border-radius:10px;padding:14px 16px;margin-top:16px;font-size:14px;color:#374151;line-height:1.6;border:1px solid #dbeafe}

/* ── Comments ── */
.comments-wrap{background:#fff;border-radius:14px;border:1px solid #dbeafe;overflow:hidden}
.comments-hd{padding:16px 22px;border-bottom:1px solid #f8fafc;font-size:14px;font-weight:600;color:#1e293b;display:flex;align-items:center;gap:8px}
.comment{padding:16px 22px;border-bottom:1px solid #f1f5f9;display:flex;gap:12px}
.comment:last-child{border-bottom:none}
.comment-av{width:34px;height:34px;border-radius:50%;background:linear-gradient(135deg,#2563eb,#1e40af);color:#fff;display:flex;align-items:center;justify-content:center;font-size:13px;font-weight:700;flex-shrink:0}
.comment-meta{font-size:11px;color:#94a3b8;margin-bottom:5px}
.comment-text{font-size:13.5px;color:#374151;line-height:1.55}
.comment-form{padding:16px 22px;background:#f1f5f9;border-top:1px solid #dbeafe;display:flex;gap:10px;align-items:flex-end}
.comment-form textarea{flex:1;padding:10px 14px;border:1.5px solid #e5e7eb;border-radius:9px;font-size:13px;font-family:'Inter',sans-serif;resize:none;outline:none;background:#fff;transition:border-color .2s}
.comment-form textarea:focus{border-color:#2563eb;box-shadow:0 0 0 3px rgba(37,99,235,.1)}
.no-comments{padding:28px 22px;text-align:center;color:#94a3b8;font-size:13px}

/* ── Members ── */
.member-row{display:flex;align-items:center;justify-content:space-between;padding:14px 22px;border-bottom:1px solid #f8fafc}
.member-row:last-child{border-bottom:none}
.member-info{display:flex;align-items:center;gap:12px}
.member-av{width:40px;height:40px;border-radius:50%;background:linear-gradient(135deg,#2563eb,#1e40af);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:16px}
.member-email{font-size:14px;font-weight:500;color:#1e293b}
.member-name{font-size:12px;color:#64748b;margin-top:2px}
.member-add-form{padding:20px 22px;border-top:1px solid #dbeafe;display:flex;gap:10px;align-items:flex-end}
.member-add-form .form-control{max-width:280px}

/* ── Activity timeline ── */
.timeline{padding:20px 22px}
.tl-item{display:flex;gap:14px;margin-bottom:18px;position:relative}
.tl-item:not(:last-child)::before{content:'';position:absolute;left:15px;top:32px;bottom:-18px;width:1.5px;background:#f1f5f9}
.tl-dot{width:32px;height:32px;border-radius:50%;background:#f8fafc;border:2px solid #dbeafe;display:flex;align-items:center;justify-content:center;font-size:15px;flex-shrink:0}
.tl-content{flex:1;padding-top:4px}
.tl-text{font-size:13.5px;color:#1e293b;line-height:1.4}
.tl-time{font-size:11px;color:#94a3b8;margin-top:3px}
.tl-badge{display:inline-flex;align-items:center;background:#dbeafe;color:#2563eb;padding:2px 8px;border-radius:20px;font-size:10.5px;font-weight:600;margin-right:5px}

/* ── Overdue / My Tasks table ── */
.data-table{width:100%;border-collapse:collapse}
.data-table th{text-align:left;padding:10px 14px;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:#64748b;background:#f1f5f9;border-bottom:2px solid #dbeafe}
.data-table td{padding:13px 14px;border-bottom:1px solid #f8fafc;font-size:13.5px;color:#374151;vertical-align:middle}
.data-table tr:last-child td{border-bottom:none}
.data-table tr:hover td{background:#fdfaff}

/* ── Filter chips ── */
.filter-row{display:flex;gap:6px;margin-bottom:20px;flex-wrap:wrap;align-items:center}
.filter-chip{padding:6px 16px;border-radius:20px;font-size:12.5px;font-weight:500;color:#64748b;background:#fff;border:1.5px solid #e2e8f0;cursor:pointer;text-decoration:none;transition:all .18s}
.filter-chip:hover{border-color:#93c5fd;color:#2563eb}
.filter-chip.active{background:#2563eb;color:#fff;border-color:#2563eb}

/* ── Misc ── */
.section-title{font-size:15px;font-weight:600;color:#1e293b;margin-bottom:16px;display:flex;align-items:center;gap:8px}
.gap-row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.empty{text-align:center;padding:50px 20px;color:#94a3b8}
.empty i{font-size:48px;color:#bfdbfe;display:block;margin-bottom:14px}
.empty h3{font-size:17px;font-weight:600;color:#64748b;margin-bottom:6px}
.empty p{font-size:13px}
.confirm-card{background:#fff;border-radius:14px;padding:30px;border:1px solid #dbeafe;max-width:500px}
</style>"""

_ACTION_META = {
    "create_project": ("🏗", "Проект создан"),
    "create_task":    ("✅", "Задача создана"),
    "status_change":  ("🔄", "Статус изменён"),
    "edit_task":      ("✏️", "Задача изменена"),
    "add_member":     ("👤", "Участник добавлен"),
    "remove_member":  ("🚫", "Участник удалён"),
    "assign_task":    ("📌", "Исполнитель назначен"),
    "add_comment":    ("💬", "Комментарий"),
}

_PROJ_COLORS = ["color-0"]


def _head(title: str = "") -> str:
    t = (escape(title) + " — " if title else "") + "Менеджер задач"
    return (f'<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{t}</title>'
            f'<link href="{_GF}" rel="stylesheet">'
            f'<link href="{_BI}" rel="stylesheet">'
            f'{_CSS}')


def layout_auth(body: str) -> str:
    return f'<!DOCTYPE html><html lang="ru"><head>{_head()}</head><body><div class="auth-wrap">{body}</div></body></html>'


def layout(body: str, title: str = "") -> str:
    path = request.path
    nav_items = [
        ("/",          "bi-house",              "Главная"),
        ("/projects",  "bi-grid-3x3-gap",       "Проекты"),
        ("/my_tasks",  "bi-check2-square",       "Мои задачи"),
        ("/overdue",   "bi-exclamation-circle",  "Просроченные"),
    ]
    nav_html = "".join(
        f'<a href="{h}" class="{"active" if path == h else ""}"><i class="bi {ic}"></i>{lb}</a>'
        for h, ic, lb in nav_items
    )
    av = avatar_letter(current_user.email)
    uname = escape(display_name(current_user.email))
    uemail = escape(current_user.email)
    return (
        f'<!DOCTYPE html><html lang="ru"><head>{_head(title)}</head><body>'
        f'<div class="app">'
        f'<aside class="sidebar">'
        f'<div class="sb-brand">'
        f'<div><h1>Менеджер задач</h1></div></div>'
        f'<nav class="sb-nav"><div class="sb-section">Навигация</div>{nav_html}</nav>'
        f'<div class="sb-footer"><div class="sb-user">'
        f'<div class="sb-av">{av}</div>'
        f'<div class="sb-user-info"><div class="sb-name">{uname}</div><div class="sb-email">{uemail}</div></div>'
        f'<a href="/logout" class="sb-logout" title="Выйти"><i class="bi bi-box-arrow-right"></i></a>'
        f'</div></div></aside>'
        f'<main class="main">{body}</main></div></body></html>'
    )


def status_badge(status: str) -> str:
    icons  = {"new": "bi-circle", "in_progress": "bi-arrow-repeat", "done": "bi-check-circle-fill"}
    labels = {"new": "Новая", "in_progress": "В работе", "done": "Готово"}
    return (f'<span class="badge badge-{status}">'
            f'<i class="bi {icons.get(status, "bi-circle")}"></i>'
            f'{labels.get(status, status)}</span>')


def priority_badge(priority: str) -> str:
    icons  = {"low": "bi-arrow-down", "medium": "bi-dash", "high": "bi-arrow-up"}
    labels = {"low": "Низкий", "medium": "Средний", "high": "Высокий"}
    return (f'<span class="badge badge-{priority}">'
            f'<i class="bi {icons.get(priority, "bi-dash")}"></i>'
            f'{labels.get(priority, priority)}</span>')


def _task_card_html(t, show_project: bool = False) -> str:
    """Карточка задачи для канбан-доски."""
    title = escape(t.title)
    today = date.today()

    overdue_html = ""
    if t.due_date and t.due_date < today and t.status != "done":
        overdue_html = '<span class="overdue-chip"><i class="bi bi-exclamation-triangle-fill"></i>просрочена</span>'

    deadline_html = ""
    if t.due_date:
        dl_class = "overdue-chip" if (t.due_date < today and t.status != "done") else "deadline-chip"
        deadline_html = f'<span class="{dl_class}"><i class="bi bi-calendar3"></i>{t.due_date.isoformat()}</span>'

    assignee_html = ""
    if t.assignee_id:
        u = db.session.get(User, t.assignee_id)
        if u:
            av = avatar_letter(u.email)
            assignee_html = (f'<span class="assignee-chip">'
                             f'<span class="cav">{av}</span>'
                             f'{escape(display_name(u.email))}</span>')

    next_labels = {"new": ("Начать", "btn-success btn-xs"), "in_progress": ("Готово", "btn-primary btn-xs"), "done": ("Переоткрыть", "btn-secondary btn-xs")}
    next_label, next_cls = next_labels.get(t.status, ("→", "btn-secondary btn-xs"))

    proj_html = ""
    if show_project:
        proj = db.session.get(Project, t.project_id)
        if proj:
            proj_html = f'<div style="font-size:11px;color:#94a3b8;margin-bottom:6px"><i class="bi bi-grid-3x3-gap" style="margin-right:3px"></i>{escape(proj.name)}</div>'

    desc_html = ""
    if t.description:
        desc_short = escape(t.description[:70]) + ("…" if len(t.description) > 70 else "")
        desc_html = f'<div style="font-size:12px;color:#64748b;margin-bottom:8px;line-height:1.45;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical">{desc_short}</div>'

    return (
        f'<div class="task-card" onclick="window.location=\'/task/{t.id}\'">'
        f'{proj_html}'
        f'<div class="task-card-title">{title}</div>'
        f'{desc_html}'
        f'<div class="task-card-meta">{priority_badge(t.priority)}{deadline_html}{overdue_html}</div>'
        f'<div class="task-card-foot">'
        f'{assignee_html}'
        f'<div style="display:flex;gap:5px;margin-left:auto" onclick="event.stopPropagation()">'
        f'<a href="/task/{t.id}" class="btn btn-ghost btn-xs"><i class="bi bi-arrow-right-circle"></i></a>'
        f'<form method="post" action="/change_status/{t.id}" style="margin:0">'
        f'<button type="submit" class="btn {next_cls}">{next_label}</button></form>'
        f'</div></div></div>'
    )


# ─── Auth ─────────────────────────────────────────────────────────────────────

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        if not email or not password:
            return layout_auth(_auth_card(
                '<div class="alert alert-warning"><i class="bi bi-exclamation-triangle"></i>Заполните email и пароль</div>'
                + _register_form()))

        if User.query.filter_by(email=email).first():
            return layout_auth(_auth_card(
                '<div class="alert alert-warning"><i class="bi bi-exclamation-triangle"></i>Пользователь с таким email уже существует</div>'
                + _register_form()))

        new_user = User(email=email, password=generate_password_hash(password))
        db.session.add(new_user)
        db.session.commit()
        return redirect(url_for("login"))

    return layout_auth(_auth_card(_register_form()))


def _register_form() -> str:
    return """
    <div class="form-group"><label class="form-label">Email</label>
    <input type="email" name="email" class="form-control" placeholder="you@example.com" autofocus></div>
    <div class="form-group"><label class="form-label">Пароль</label>
    <input type="password" name="password" class="form-control" placeholder="Придумайте пароль"></div>
    <button type="submit" class="btn btn-primary" style="width:100%"><i class="bi bi-person-plus"></i>Зарегистрироваться</button>
    <a href="/login" class="auth-link">Уже есть аккаунт? Войти</a>"""


def _login_form() -> str:
    return """
    <div class="form-group"><label class="form-label">Email</label>
    <input type="email" name="email" class="form-control" placeholder="you@example.com" autofocus></div>
    <div class="form-group"><label class="form-label">Пароль</label>
    <input type="password" name="password" class="form-control" placeholder="Ваш пароль"></div>
    <button type="submit" class="btn btn-primary" style="width:100%"><i class="bi bi-box-arrow-in-right"></i>Войти</button>
    <a href="/register" class="auth-link">Нет аккаунта? Зарегистрироваться</a>"""


def _auth_card(body: str, action: str = "") -> str:
    return (
        f'<div class="auth-card"><div class="auth-logo">'
        f'<h1>Менеджер задач</h1><p>Система управления задачами для командной работы</p>'
        f'</div><form method="post" action="{action}">{body}</form></div>'
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for("home"))
        return layout_auth(_auth_card(
            '<div class="alert alert-danger"><i class="bi bi-x-circle"></i>Неверный email или пароль</div>'
            + _login_form()))

    return layout_auth(_auth_card(_login_form()))


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


# ─── Dashboard ────────────────────────────────────────────────────────────────

@app.route("/")
@login_required
def home():
    project_ids = _user_project_ids()
    n_projects = len(project_ids)
    n_my_tasks = Task.query.filter(Task.assignee_id == current_user.id, Task.status != "done").count()
    n_overdue = (
        Task.query.filter(
            Task.project_id.in_(project_ids),
            Task.due_date.isnot(None),
            Task.due_date < date.today(),
            Task.status != "done",
        ).count()
        if project_ids else 0
    )

    # Recent activity
    recent_logs = (
        ActivityLog.query
        .filter(ActivityLog.project_id.in_(project_ids))
        .order_by(ActivityLog.created_at.desc())
        .limit(8).all()
        if project_ids else []
    )
    proj_map = {p.id: p.name for p in Project.query.filter(Project.id.in_(project_ids)).all()} if project_ids else {}

    tl_html = ""
    for log in recent_logs:
        emoji, label = _ACTION_META.get(log.action, ("📋", log.action))
        ts = log.created_at.strftime("%d.%m %H:%M")
        proj_name = escape(proj_map.get(log.project_id, "—"))
        details = escape(log.details or "")
        tl_html += (
            f'<div class="tl-item">'
            f'<div class="tl-dot">{emoji}</div>'
            f'<div class="tl-content">'
            f'<div class="tl-text"><span class="tl-badge">{label}</span>{details}</div>'
            f'<div class="tl-time">{ts} · {proj_name}</div>'
            f'</div></div>'
        )
    if not tl_html:
        tl_html = '<div class="no-comments" style="padding:28px">Активности пока нет. Создайте проект и первую задачу!</div>'

    uname = escape(display_name(current_user.email))
    body = (
        f'<div class="ph"><div class="ph-left">'
        f'<h2>Добро пожаловать, {uname} 👋</h2>'
        f'<p>Вот что происходит в ваших проектах</p></div>'
        f'<a href="/create_project" class="btn btn-primary"><i class="bi bi-plus-lg"></i>Новый проект</a></div>'
        f'<div class="stats">'
        f'<div class="stat"><div class="stat-ic ic-purple"><i class="bi bi-grid-3x3-gap"></i></div>'
        f'<div><div class="stat-val">{n_projects}</div><div class="stat-lbl">Проектов</div></div></div>'
        f'<div class="stat"><div class="stat-ic ic-amber"><i class="bi bi-check2-square"></i></div>'
        f'<div><div class="stat-val">{n_my_tasks}</div><div class="stat-lbl">Активных задач</div></div></div>'
        f'<div class="stat"><div class="stat-ic ic-red"><i class="bi bi-exclamation-circle"></i></div>'
        f'<div><div class="stat-val">{n_overdue}</div><div class="stat-lbl">Просрочено</div></div></div>'
        f'</div>'
        f'<div class="card"><div class="card-hd"><h3><i class="bi bi-activity"></i>Последние события</h3>'
        f'<a href="/projects" class="btn btn-ghost btn-sm">Все проекты</a></div>'
        f'<div class="timeline">{tl_html}</div></div>'
    )
    return layout(body, "Главная")


# ─── My Tasks ─────────────────────────────────────────────────────────────────

@app.route("/my_tasks")
@login_required
def my_tasks():
    status_filter = request.args.get("status", "all")
    only_overdue = request.args.get("overdue") == "1"

    q = Task.query.filter(Task.assignee_id == current_user.id)
    if status_filter != "all":
        q = q.filter(Task.status == status_filter)
    if only_overdue:
        q = q.filter(Task.due_date.isnot(None), Task.due_date < date.today(), Task.status != "done")
    tasks = q.order_by(Task.due_date.asc()).all()

    # Filter chips
    statuses = [("all", "Все"), ("new", "Новые"), ("in_progress", "В работе"), ("done", "Готово")]
    chips = ""
    for s, lbl in statuses:
        ov = "1" if only_overdue else ""
        active = " active" if status_filter == s else ""
        chips += f'<a href="/my_tasks?status={s}&overdue={ov}" class="filter-chip{active}">{lbl}</a>'
    ov_label = "Убрать фильтр просрочки" if only_overdue else "Только просроченные"
    ov_active = " active" if only_overdue else ""
    chips += f'<a href="/my_tasks?status={status_filter}&overdue={"0" if only_overdue else "1"}" class="filter-chip{ov_active}"><i class="bi bi-exclamation-circle" style="font-size:12px"></i>{ov_label}</a>'

    rows = ""
    for t in tasks:
        project = db.session.get(Project, t.project_id)
        if not project or not require_project_member(project.id):
            continue
        dl = t.due_date.isoformat() if t.due_date else "—"
        overdue_html = ""
        if t.due_date and t.due_date < date.today() and t.status != "done":
            overdue_html = ' <span class="overdue-chip"><i class="bi bi-exclamation-triangle-fill"></i>просрочена</span>'
        rows += (
            f'<tr>'
            f'<td><a href="/task/{t.id}" style="color:#2563eb;font-weight:500">{escape(t.title)}</a>{overdue_html}</td>'
            f'<td><a href="/project/{project.id}" style="color:#64748b;font-size:13px">{escape(project.name)}</a></td>'
            f'<td>{status_badge(t.status)}</td>'
            f'<td>{priority_badge(t.priority)}</td>'
            f'<td style="color:#64748b;font-size:13px">{dl}</td>'
            f'</tr>'
        )
    table = (
        f'<div class="card"><table class="data-table">'
        f'<thead><tr><th>Задача</th><th>Проект</th><th>Статус</th><th>Приоритет</th><th>Дедлайн</th></tr></thead>'
        f'<tbody>{rows if rows else "<tr><td colspan=5><div class=empty><i class=\'bi bi-inbox\'></i><h3>Задач нет</h3><p>Вам пока не назначено задач</p></div></td></tr>"}</tbody>'
        f'</table></div>'
    )
    body = (
        f'<div class="ph"><div class="ph-left"><h2>Мои задачи</h2><p>Задачи, где вы назначены исполнителем</p></div></div>'
        f'<div class="filter-row">{chips}</div>'
        f'{table}'
    )
    return layout(body, "Мои задачи")


# ─── Projects ─────────────────────────────────────────────────────────────────

@app.route("/projects")
@login_required
def projects():
    owned_ids = {p.id for p in Project.query.filter_by(owner_id=current_user.id).all()}
    member_ids = {pm.project_id for pm in ProjectMember.query.filter_by(user_id=current_user.id).all()}
    project_ids = list(owned_ids | member_ids)
    user_projects = Project.query.filter(Project.id.in_(project_ids)).order_by(Project.created_at.desc()).all() if project_ids else []

    cards = ""
    for i, p in enumerate(user_projects):
        color = _PROJ_COLORS[p.id % len(_PROJ_COLORS)]
        role = "owner" if p.owner_id == current_user.id else "member"
        role_badge = f'<span class="badge badge-{role}">{"владелец" if role == "owner" else "участник"}</span>'
        n_tasks = Task.query.filter_by(project_id=p.id).count()
        n_done = Task.query.filter_by(project_id=p.id, status="done").count()
        n_members = ProjectMember.query.filter_by(project_id=p.id).count()
        desc = escape(p.description or "")
        desc_html = f'<p title="{desc}">{desc[:60] + "…" if len(desc) > 60 else desc}</p>' if desc else '<p style="color:rgba(255,255,255,.4);font-style:italic">Без описания</p>'
        cards += (
            f'<div class="proj-card" onclick="window.location=\'/project/{p.id}\'">'
            f'<div class="proj-top {color}">'
            f'<h3>{escape(p.name)}</h3>{desc_html}</div>'
            f'<div class="proj-body">'
            f'<div class="proj-meta">'
            f'<span><i class="bi bi-check2-square"></i>{n_done}/{n_tasks} задач</span>'
            f'<span><i class="bi bi-people"></i>{n_members} участн.</span>'
            f'</div></div>'
            f'<div class="proj-foot">{role_badge}'
            f'<a href="/project/{p.id}" class="btn btn-primary btn-sm" style="margin-left:auto" onclick="event.stopPropagation()"><i class="bi bi-arrow-right"></i>Открыть</a>'
            f'</div></div>'
        )

    if not cards:
        cards = ('<div class="empty" style="grid-column:1/-1">'
                 '<i class="bi bi-grid-3x3-gap"></i>'
                 '<h3>Проектов пока нет</h3>'
                 '<p>Создайте первый проект, чтобы начать работу</p></div>')

    body = (
        f'<div class="ph"><div class="ph-left"><h2>Проекты</h2><p>Все ваши проекты</p></div>'
        f'<a href="/create_project" class="btn btn-primary"><i class="bi bi-plus-lg"></i>Создать проект</a></div>'
        f'<div class="proj-grid">{cards}</div>'
    )
    return layout(body, "Проекты")


@app.route("/create_project", methods=["GET", "POST"])
@login_required
def create_project():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        description = (request.form.get("description") or "").strip()
        if not name:
            return layout(_create_project_form('<div class="alert alert-warning"><i class="bi bi-exclamation-triangle"></i>Введите название проекта</div>'), "Новый проект")

        new_project = Project(name=name, description=description, owner_id=current_user.id)
        db.session.add(new_project)
        db.session.flush()
        db.session.add(ProjectMember(project_id=new_project.id, user_id=current_user.id, role="owner"))
        log_event(new_project.id, "create_project", "project", new_project.id, f"Создан проект: {new_project.name}")
        db.session.commit()
        return redirect(url_for("projects"))

    return layout(_create_project_form(), "Новый проект")


def _create_project_form(alert: str = "") -> str:
    return (
        f'<a href="/projects" class="back-link"><i class="bi bi-arrow-left"></i>Назад к проектам</a>'
        f'<div class="ph"><div class="ph-left"><h2>Новый проект</h2></div></div>'
        f'<div class="form-card"><form method="post">{alert}'
        f'<div class="form-group"><label class="form-label">Название проекта</label>'
        f'<input type="text" name="name" class="form-control" placeholder="Например: Разработка сайта" autofocus></div>'
        f'<div class="form-group"><label class="form-label">Описание <span style="color:#94a3b8;font-weight:400">(необязательно)</span></label>'
        f'<textarea name="description" class="form-control" rows="3" placeholder="Краткое описание проекта"></textarea></div>'
        f'<div class="gap-row">'
        f'<button type="submit" class="btn btn-primary"><i class="bi bi-plus-lg"></i>Создать</button>'
        f'<a href="/projects" class="btn btn-secondary">Отмена</a>'
        f'</div></form></div>'
    )


# ─── Project detail (Kanban) ───────────────────────────────────────────────────

@app.route("/project/<int:project_id>")
@login_required
def view_project(project_id):
    project = require_project_member(project_id)
    if not project:
        return layout('<div class="alert alert-danger"><i class="bi bi-x-circle"></i>Нет доступа</div><a href="/projects" class="btn btn-secondary">К проектам</a>')

    tasks = Task.query.filter_by(project_id=project_id).all()
    cols = {"new": [], "in_progress": [], "done": []}
    for t in tasks:
        cols.get(t.status, cols["new"]).append(t)

    def render_col(status, label, dot_cls):
        cards_html = "".join(_task_card_html(t) for t in cols[status])
        if not cards_html:
            cards_html = f'<div class="k-empty"><i class="bi bi-inbox" style="font-size:28px;display:block;margin-bottom:8px"></i>Нет задач</div>'
        return (
            f'<div class="k-col">'
            f'<div class="k-col-hd">'
            f'<span class="k-col-title"><span class="k-dot {dot_cls}"></span>{label}</span>'
            f'<span class="k-count">{len(cols[status])}</span></div>'
            f'{cards_html}</div>'
        )

    kanban = (
        f'<div class="kanban">'
        f'{render_col("new", "Новые", "dot-new")}'
        f'{render_col("in_progress", "В работе", "dot-in_progress")}'
        f'{render_col("done", "Готово", "dot-done")}'
        f'</div>'
    )

    is_owner = project.owner_id == current_user.id
    owner_btns = ""
    if is_owner:
        owner_btns = (
            f'<a href="/project/{project_id}/members" class="btn btn-secondary btn-sm"><i class="bi bi-people"></i>Участники</a>'
            f'<a href="/delete_project/{project_id}" class="btn btn-danger btn-sm"><i class="bi bi-trash"></i>Удалить</a>'
        )

    desc_html = f'<p style="color:#64748b;font-size:14px;margin-bottom:20px">{escape(project.description)}</p>' if project.description else ""

    body = (
        f'<a href="/projects" class="back-link"><i class="bi bi-arrow-left"></i>Проекты</a>'
        f'<div class="ph"><div class="ph-left"><h2>{escape(project.name)}</h2></div>'
        f'<div class="gap-row">'
        f'<a href="/create_task/{project_id}" class="btn btn-primary"><i class="bi bi-plus-lg"></i>Новая задача</a>'
        f'<a href="/project/{project_id}/activity" class="btn btn-secondary btn-sm"><i class="bi bi-activity"></i>Журнал</a>'
        f'{owner_btns}</div></div>'
        f'{desc_html}'
        f'{kanban}'
    )
    return layout(body, escape(project.name))


# ─── Tasks ────────────────────────────────────────────────────────────────────

@app.route("/create_task/<int:project_id>", methods=["GET", "POST"])
@login_required
def create_task(project_id):
    project = require_project_member(project_id)
    if not project:
        return layout('<div class="alert alert-danger"><i class="bi bi-x-circle"></i>Нет доступа</div><a href="/projects" class="btn btn-secondary">К проектам</a>')

    members = get_project_members(project_id)

    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        due_date_str = (request.form.get("due_date") or "").strip()
        assignee_id_raw = request.form.get("assignee_id")
        description = (request.form.get("description") or "").strip()
        priority = request.form.get("priority", "medium")

        if not title:
            return layout(_create_task_form(project, members, '<div class="alert alert-warning"><i class="bi bi-exclamation-triangle"></i>Введите название задачи</div>'), "Новая задача")

        due_date_val = None
        if due_date_str:
            try:
                due_date_val = date.fromisoformat(due_date_str)
            except ValueError:
                return layout(_create_task_form(project, members, '<div class="alert alert-warning"><i class="bi bi-exclamation-triangle"></i>Неверный формат даты</div>'), "Новая задача")

        assignee_id = None
        if assignee_id_raw:
            try:
                aid = int(assignee_id_raw)
                if any(m.id == aid for m in members):
                    assignee_id = aid
            except (ValueError, TypeError):
                pass

        if priority not in ("low", "medium", "high"):
            priority = "medium"

        new_task = Task(title=title, description=description, priority=priority,
                        project_id=project_id, due_date=due_date_val, assignee_id=assignee_id)
        db.session.add(new_task)
        db.session.flush()
        details = f"Создана задача: {new_task.title}"
        if new_task.due_date:
            details += f", дедлайн {new_task.due_date}"
        log_event(project_id, "create_task", "task", new_task.id, details)
        db.session.commit()
        return redirect(url_for("view_project", project_id=project_id))

    return layout(_create_task_form(project, members), "Новая задача")


def _create_task_form(project, members, alert: str = "") -> str:
    assignee_opts = '<option value="">— не назначен</option>'
    for u in members:
        assignee_opts += f'<option value="{u.id}">{escape(u.email)}</option>'
    priority_opts = ""
    for val, lbl in [("low", "Низкий"), ("medium", "Средний"), ("high", "Высокий")]:
        sel = ' selected' if val == "medium" else ""
        priority_opts += f'<option value="{val}"{sel}>{lbl}</option>'
    return (
        f'<a href="/project/{project.id}" class="back-link"><i class="bi bi-arrow-left"></i>{escape(project.name)}</a>'
        f'<div class="ph"><div class="ph-left"><h2>Новая задача</h2></div></div>'
        f'<div class="form-card"><form method="post">{alert}'
        f'<div class="form-group"><label class="form-label">Название</label>'
        f'<input type="text" name="title" class="form-control" placeholder="Название задачи" autofocus></div>'
        f'<div class="form-group"><label class="form-label">Описание <span style="color:#94a3b8;font-weight:400">(необязательно)</span></label>'
        f'<textarea name="description" class="form-control" rows="3" placeholder="Подробности задачи"></textarea></div>'
        f'<div class="form-row">'
        f'<div class="form-group"><label class="form-label">Приоритет</label>'
        f'<select name="priority" class="form-control">{priority_opts}</select></div>'
        f'<div class="form-group"><label class="form-label">Дедлайн</label>'
        f'<input type="date" name="due_date" class="form-control"></div></div>'
        f'<div class="form-group"><label class="form-label">Исполнитель</label>'
        f'<select name="assignee_id" class="form-control">{assignee_opts}</select></div>'
        f'<div class="gap-row">'
        f'<button type="submit" class="btn btn-primary"><i class="bi bi-plus-lg"></i>Создать задачу</button>'
        f'<a href="/project/{project.id}" class="btn btn-secondary">Отмена</a>'
        f'</div></form></div>'
    )


@app.route("/change_status/<int:task_id>", methods=["POST"])
@login_required
def change_status(task_id):
    task = db.session.get(Task, task_id)
    if not task:
        return redirect(url_for("projects"))
    project = require_project_member(task.project_id)
    if not project:
        return redirect(url_for("projects"))

    old_status = task.status
    next_map = {"new": "in_progress", "in_progress": "done", "done": "new"}
    task.status = next_map.get(task.status, "new")
    log_event(task.project_id, "status_change", "task", task.id, f"{old_status} → {task.status}")
    db.session.commit()
    # Redirect back to referrer or project
    ref = request.referrer
    if ref and "/task/" in ref:
        return redirect(url_for("view_task", task_id=task_id))
    return redirect(url_for("view_project", project_id=task.project_id))


@app.route("/task/<int:task_id>")
@login_required
def view_task(task_id):
    task = db.session.get(Task, task_id)
    if not task:
        return layout('<div class="alert alert-warning"><i class="bi bi-question-circle"></i>Задача не найдена</div><a href="/projects" class="btn btn-secondary">К проектам</a>')
    project = require_project_member(task.project_id)
    if not project:
        return layout('<div class="alert alert-danger"><i class="bi bi-x-circle"></i>Нет доступа</div><a href="/projects" class="btn btn-secondary">К проектам</a>')

    assignee_email = "—"
    assignee_av = ""
    if task.assignee_id:
        u = db.session.get(User, task.assignee_id)
        if u:
            assignee_email = escape(u.email)
            assignee_av = f'<div style="display:flex;align-items:center;gap:8px"><div class="sb-av" style="width:26px;height:26px;font-size:11px">{avatar_letter(u.email)}</div>{assignee_email}</div>'

    members = get_project_members(task.project_id)
    assignee_opts = f'<option value="" {"selected" if not task.assignee_id else ""}>— снять назначение</option>'
    for u in members:
        sel = " selected" if task.assignee_id == u.id else ""
        assignee_opts += f'<option value="{u.id}"{sel}>{escape(u.email)}</option>'

    dl = task.due_date.isoformat() if task.due_date else "—"
    today = date.today()
    overdue_html = ""
    if task.due_date and task.due_date < today and task.status != "done":
        overdue_html = ' <span class="overdue-chip"><i class="bi bi-exclamation-triangle-fill"></i>просрочена</span>'

    desc_html = f'<div class="task-desc-block">{escape(task.description)}</div>' if task.description else ""

    next_map = {"new": ("Начать задачу", "btn-success"), "in_progress": ("Отметить готовой", "btn-primary"), "done": ("Переоткрыть", "btn-secondary")}
    next_label, next_cls = next_map.get(task.status, ("Сменить статус", "btn-secondary"))

    comments = TaskComment.query.filter_by(task_id=task_id).order_by(TaskComment.created_at.asc()).all()
    comments_html = ""
    for c in comments:
        author = db.session.get(User, c.author_id)
        av_letter = avatar_letter(author.email if author else "?")
        author_name = escape(display_name(author.email)) if author else "?"
        ts = c.created_at.strftime("%d.%m.%Y %H:%M")
        comments_html += (
            f'<div class="comment">'
            f'<div class="comment-av">{av_letter}</div>'
            f'<div><div class="comment-meta">{author_name} · {ts}</div>'
            f'<div class="comment-text">{escape(c.text)}</div></div></div>'
        )

    body = (
        f'<a href="/project/{project.id}" class="back-link"><i class="bi bi-arrow-left"></i>{escape(project.name)}</a>'
        f'<div class="task-hd">'
        f'<div class="task-hd-title">{escape(task.title)}{overdue_html}</div>'
        f'{desc_html}'
        f'<div class="task-meta-grid">'
        f'<div><div class="meta-lbl">Статус</div><div class="meta-val">{status_badge(task.status)}</div></div>'
        f'<div><div class="meta-lbl">Приоритет</div><div class="meta-val">{priority_badge(task.priority)}</div></div>'
        f'<div><div class="meta-lbl">Дедлайн</div><div class="meta-val" style="font-size:13px">{dl}</div></div>'
        f'<div style="grid-column:span 2"><div class="meta-lbl">Исполнитель</div><div class="meta-val">{assignee_av or assignee_email}</div></div>'
        f'<div><div class="meta-lbl">Создана</div><div class="meta-val" style="font-size:13px">{task.created_at.strftime("%d.%m.%Y") if task.created_at else "—"}</div></div>'
        f'</div>'
        f'<div class="task-actions">'
        f'<form method="post" action="/change_status/{task.id}" style="margin:0">'
        f'<button type="submit" class="btn {next_cls}"><i class="bi bi-arrow-repeat"></i>{next_label}</button></form>'
        f'<a href="/edit_task/{task.id}" class="btn btn-secondary"><i class="bi bi-pencil"></i>Редактировать</a>'
        f'</div></div>'
        # Assign form
        f'<div class="card" style="max-width:440px">'
        f'<div class="card-hd"><h3><i class="bi bi-person-check"></i>Назначить исполнителя</h3></div>'
        f'<div class="card-body"><form method="post" action="/task/{task.id}/assign" style="display:flex;gap:8px">'
        f'<select name="assignee_id" class="form-control">{assignee_opts}</select>'
        f'<button type="submit" class="btn btn-primary btn-sm" style="white-space:nowrap">Сохранить</button>'
        f'</form></div></div>'
        # Comments
        f'<div class="comments-wrap">'
        f'<div class="comments-hd"><i class="bi bi-chat-dots"></i>Комментарии ({len(comments)})</div>'
        f'{comments_html if comments_html else "<div class=no-comments>Комментариев пока нет. Будьте первым!</div>"}'
        f'<div class="comment-form">'
        f'<form method="post" action="/task/{task.id}/comment" style="display:flex;gap:10px;width:100%;align-items:flex-end">'
        f'<textarea name="text" rows="2" placeholder="Написать комментарий…" required></textarea>'
        f'<button type="submit" class="btn btn-primary btn-sm"><i class="bi bi-send"></i></button>'
        f'</form></div></div>'
    )
    return layout(body, escape(task.title))


@app.route("/task/<int:task_id>/assign", methods=["POST"])
@login_required
def task_assign(task_id):
    task = db.session.get(Task, task_id)
    if not task:
        return redirect(url_for("projects"))
    project = require_project_member(task.project_id)
    if not project:
        return redirect(url_for("projects"))

    assignee_id_raw = request.form.get("assignee_id")
    new_assignee_id = None
    if assignee_id_raw:
        members = get_project_members(task.project_id)
        try:
            aid = int(assignee_id_raw)
            if any(m.id == aid for m in members):
                new_assignee_id = aid
        except (ValueError, TypeError):
            pass

    old_id = task.assignee_id
    task.assignee_id = new_assignee_id
    old_u = db.session.get(User, old_id) if old_id else None
    new_u = db.session.get(User, new_assignee_id) if new_assignee_id else None
    old_email = old_u.email if old_u else "—"
    new_email = new_u.email if new_u else "—"
    log_event(task.project_id, "assign_task", "task", task.id, f"Исполнитель: {old_email} → {new_email}")
    db.session.commit()
    return redirect(url_for("view_task", task_id=task_id))


@app.route("/task/<int:task_id>/comment", methods=["POST"])
@login_required
def task_comment(task_id):
    task = db.session.get(Task, task_id)
    if not task:
        return redirect(url_for("projects"))
    project = require_project_member(task.project_id)
    if not project:
        return redirect(url_for("projects"))

    text = (request.form.get("text") or "").strip()
    if not text:
        return redirect(url_for("view_task", task_id=task_id))

    comment = TaskComment(task_id=task_id, author_id=current_user.id, text=text)
    db.session.add(comment)
    db.session.flush()
    log_event(task.project_id, "add_comment", "comment", comment.id, text[:80] + ("…" if len(text) > 80 else ""))
    db.session.commit()
    return redirect(url_for("view_task", task_id=task_id))


@app.route("/edit_task/<int:task_id>", methods=["GET", "POST"])
@login_required
def edit_task(task_id):
    task = db.session.get(Task, task_id)
    if not task:
        return layout('<div class="alert alert-warning"><i class="bi bi-question-circle"></i>Задача не найдена</div><a href="/projects" class="btn btn-secondary">К проектам</a>')
    project = require_project_member(task.project_id)
    if not project:
        return layout('<div class="alert alert-danger"><i class="bi bi-x-circle"></i>Нет доступа</div><a href="/projects" class="btn btn-secondary">К проектам</a>')

    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        if not title:
            return layout(_edit_task_form(task, project, '<div class="alert alert-warning"><i class="bi bi-exclamation-triangle"></i>Название не может быть пустым</div>'), "Редактирование")
        task.title = title
        task.description = (request.form.get("description") or "").strip()
        new_priority = request.form.get("priority", "medium")
        if new_priority in ("low", "medium", "high"):
            task.priority = new_priority
        due_date_str = (request.form.get("due_date") or "").strip()
        if due_date_str:
            try:
                task.due_date = date.fromisoformat(due_date_str)
            except ValueError:
                pass
        else:
            task.due_date = None
        log_event(task.project_id, "edit_task", "task", task.id, f"Задача отредактирована: {task.title}")
        db.session.commit()
        return redirect(url_for("view_task", task_id=task_id))

    return layout(_edit_task_form(task, project), "Редактирование")


def _edit_task_form(task, project, alert: str = "") -> str:
    due_val = task.due_date.isoformat() if task.due_date else ""
    pr_opts = ""
    for val, lbl in [("low", "Низкий"), ("medium", "Средний"), ("high", "Высокий")]:
        sel = " selected" if task.priority == val else ""
        pr_opts += f'<option value="{val}"{sel}>{lbl}</option>'
    return (
        f'<a href="/task/{task.id}" class="back-link"><i class="bi bi-arrow-left"></i>{escape(task.title)}</a>'
        f'<div class="ph"><div class="ph-left"><h2>Редактировать задачу</h2></div></div>'
        f'<div class="form-card"><form method="post">{alert}'
        f'<div class="form-group"><label class="form-label">Название</label>'
        f'<input type="text" name="title" class="form-control" value="{escape(task.title)}"></div>'
        f'<div class="form-group"><label class="form-label">Описание</label>'
        f'<textarea name="description" class="form-control" rows="3">{escape(task.description or "")}</textarea></div>'
        f'<div class="form-row">'
        f'<div class="form-group"><label class="form-label">Приоритет</label>'
        f'<select name="priority" class="form-control">{pr_opts}</select></div>'
        f'<div class="form-group"><label class="form-label">Дедлайн</label>'
        f'<input type="date" name="due_date" class="form-control" value="{due_val}"></div></div>'
        f'<div class="gap-row">'
        f'<button type="submit" class="btn btn-primary"><i class="bi bi-check-lg"></i>Сохранить</button>'
        f'<a href="/task/{task.id}" class="btn btn-secondary">Отмена</a>'
        f'</div></form></div>'
    )


# ─── Activity ─────────────────────────────────────────────────────────────────

@app.route("/project/<int:project_id>/activity")
@login_required
def project_activity(project_id):
    project = require_project_member(project_id)
    if not project:
        return layout('<div class="alert alert-danger"><i class="bi bi-x-circle"></i>Нет доступа</div><a href="/projects" class="btn btn-secondary">К проектам</a>')

    logs = ActivityLog.query.filter_by(project_id=project_id).order_by(ActivityLog.created_at.desc()).all()

    tl_html = ""
    for log in logs:
        emoji, label = _ACTION_META.get(log.action, ("📋", log.action))
        ts = log.created_at.strftime("%d.%m.%Y %H:%M:%S")
        actor = db.session.get(User, log.actor_id)
        actor_name = escape(display_name(actor.email)) if actor else "?"
        details = escape(log.details or "")
        tl_html += (
            f'<div class="tl-item">'
            f'<div class="tl-dot">{emoji}</div>'
            f'<div class="tl-content">'
            f'<div class="tl-text"><span class="tl-badge">{label}</span>{details}</div>'
            f'<div class="tl-time">{ts} · {actor_name}</div>'
            f'</div></div>'
        )
    if not tl_html:
        tl_html = '<div class="empty"><i class="bi bi-activity"></i><h3>Событий пока нет</h3><p>Здесь будет отображаться история изменений</p></div>'

    body = (
        f'<a href="/project/{project_id}" class="back-link"><i class="bi bi-arrow-left"></i>{escape(project.name)}</a>'
        f'<div class="ph"><div class="ph-left"><h2>Журнал событий</h2><p>{escape(project.name)}</p></div></div>'
        f'<div class="card"><div class="timeline">{tl_html}</div></div>'
    )
    return layout(body, "Журнал")


# ─── Members ──────────────────────────────────────────────────────────────────

@app.route("/project/<int:project_id>/members", methods=["GET", "POST"])
@login_required
def project_members(project_id):
    project = require_project_owner(project_id)
    if not project:
        return layout('<div class="alert alert-danger"><i class="bi bi-x-circle"></i>Нет доступа</div><a href="/projects" class="btn btn-secondary">К проектам</a>')

    alert = ""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        if not email:
            alert = '<div class="alert alert-warning"><i class="bi bi-exclamation-triangle"></i>Введите email</div>'
        else:
            user = User.query.filter_by(email=email).first()
            if not user:
                alert = '<div class="alert alert-warning"><i class="bi bi-exclamation-triangle"></i>Пользователь с таким email не найден</div>'
            elif user.id == current_user.id:
                alert = '<div class="alert alert-info"><i class="bi bi-info-circle"></i>Вы уже являетесь владельцем</div>'
            elif ProjectMember.query.filter_by(project_id=project_id, user_id=user.id).first():
                alert = '<div class="alert alert-warning"><i class="bi bi-exclamation-triangle"></i>Пользователь уже в проекте</div>'
            else:
                member = ProjectMember(project_id=project_id, user_id=user.id, role="member")
                db.session.add(member)
                db.session.flush()
                log_event(project_id, "add_member", "member", member.id, f"Добавлен участник: {user.email}")
                db.session.commit()
                return redirect(url_for("project_members", project_id=project_id))

    owner = db.session.get(User, project.owner_id)
    members_html = ""
    if owner:
        av = avatar_letter(owner.email)
        name = escape(display_name(owner.email))
        email_esc = escape(owner.email)
        members_html += (
            f'<div class="member-row">'
            f'<div class="member-info"><div class="member-av">{av}</div>'
            f'<div><div class="member-email">{name}</div><div class="member-name">{email_esc}</div></div></div>'
            f'<span class="badge badge-owner">владелец</span>'
            f'</div>'
        )
    for pm in ProjectMember.query.filter_by(project_id=project_id, role="member").all():
        u = db.session.get(User, pm.user_id)
        if not u:
            continue
        av = avatar_letter(u.email)
        name = escape(display_name(u.email))
        email_esc = escape(u.email)
        members_html += (
            f'<div class="member-row">'
            f'<div class="member-info"><div class="member-av" style="background:linear-gradient(135deg,#0ea5e9,#6366f1)">{av}</div>'
            f'<div><div class="member-email">{name}</div><div class="member-name">{email_esc}</div></div></div>'
            f'<div class="gap-row"><span class="badge badge-member">участник</span>'
            f'<form method="post" action="/project/{project_id}/members/remove/{pm.id}" style="margin:0">'
            f'<button type="submit" class="btn btn-danger btn-xs" onclick="return confirm(\'Удалить участника?\')"><i class="bi bi-x-lg"></i></button>'
            f'</form></div></div>'
        )

    body = (
        f'<a href="/project/{project_id}" class="back-link"><i class="bi bi-arrow-left"></i>{escape(project.name)}</a>'
        f'<div class="ph"><div class="ph-left"><h2>Участники проекта</h2><p>{escape(project.name)}</p></div></div>'
        f'{alert}'
        f'<div class="card"><div class="card-hd"><h3><i class="bi bi-people"></i>Команда</h3></div>'
        f'{members_html}'
        f'<div class="member-add-form"><div>'
        f'<label class="form-label">Добавить участника по email</label>'
        f'<form method="post" style="display:flex;gap:10px">'
        f'<input type="email" name="email" class="form-control" placeholder="email@example.com">'
        f'<button type="submit" class="btn btn-primary btn-sm"><i class="bi bi-person-plus"></i>Добавить</button>'
        f'</form></div></div>'
        f'</div>'
    )
    return layout(body, "Участники")


@app.route("/project/<int:project_id>/members/remove/<int:member_id>", methods=["POST"])
@login_required
def remove_member(project_id, member_id):
    project = require_project_owner(project_id)
    if not project:
        return redirect(url_for("projects"))

    pm = db.session.get(ProjectMember, member_id)
    if not pm or pm.project_id != project_id or pm.role != "member":
        return redirect(url_for("project_members", project_id=project_id))

    user = db.session.get(User, pm.user_id)
    email = user.email if user else "?"
    db.session.delete(pm)
    log_event(project_id, "remove_member", "member", pm.id, f"Удалён участник: {email}")
    db.session.commit()
    return redirect(url_for("project_members", project_id=project_id))


# ─── Delete project ───────────────────────────────────────────────────────────

@app.route("/delete_project/<int:project_id>", methods=["GET", "POST"])
@login_required
def delete_project(project_id):
    project = require_project_owner(project_id)
    if not project:
        return layout('<div class="alert alert-danger"><i class="bi bi-x-circle"></i>Нет доступа</div><a href="/projects" class="btn btn-secondary">К проектам</a>')

    if request.method == "POST":
        task_ids = [t.id for t in Task.query.filter_by(project_id=project_id).all()]
        if task_ids:
            TaskComment.query.filter(TaskComment.task_id.in_(task_ids)).delete(synchronize_session=False)
        Task.query.filter_by(project_id=project_id).delete()
        ActivityLog.query.filter_by(project_id=project_id).delete()
        ProjectMember.query.filter_by(project_id=project_id).delete()
        db.session.delete(project)
        db.session.commit()
        return redirect(url_for("projects"))

    body = (
        f'<a href="/project/{project_id}" class="back-link"><i class="bi bi-arrow-left"></i>{escape(project.name)}</a>'
        f'<div class="confirm-card">'
        f'<div style="font-size:48px;margin-bottom:16px">🗑️</div>'
        f'<h2 style="font-size:20px;font-weight:700;color:#1e293b;margin-bottom:10px">Удалить проект «{escape(project.name)}»?</h2>'
        f'<p style="color:#64748b;font-size:14px;margin-bottom:24px;line-height:1.5">'
        f'Все задачи, комментарии, участники и журнал действий будут <strong>безвозвратно удалены</strong>.</p>'
        f'<div class="gap-row"><form method="post" style="margin:0">'
        f'<button type="submit" class="btn btn-danger"><i class="bi bi-trash"></i>Подтвердить удаление</button></form>'
        f'<a href="/project/{project_id}" class="btn btn-secondary">Отмена</a>'
        f'</div></div>'
    )
    return layout(body, "Удаление проекта")


# ─── Overdue ──────────────────────────────────────────────────────────────────

@app.route("/overdue")
@login_required
def overdue():
    project_ids = _user_project_ids()
    tasks = (
        Task.query.filter(
            Task.project_id.in_(project_ids),
            Task.due_date.isnot(None),
            Task.due_date < date.today(),
            Task.status != "done",
        ).order_by(Task.due_date.asc()).all()
        if project_ids else []
    )

    rows = ""
    for t in tasks:
        project = db.session.get(Project, t.project_id)
        if not project:
            continue
        days_late = (date.today() - t.due_date).days
        rows += (
            f'<tr>'
            f'<td><a href="/task/{t.id}" style="color:#2563eb;font-weight:500">{escape(t.title)}</a></td>'
            f'<td><a href="/project/{project.id}" style="color:#64748b;font-size:13px">{escape(project.name)}</a></td>'
            f'<td style="color:#dc2626;font-weight:500">{t.due_date.isoformat()}</td>'
            f'<td><span class="overdue-chip">+{days_late} дн.</span></td>'
            f'<td>{priority_badge(t.priority)}</td>'
            f'<td><a href="/task/{t.id}" class="btn btn-ghost btn-xs"><i class="bi bi-arrow-right-circle"></i>Открыть</a></td>'
            f'</tr>'
        )

    table = (
        f'<div class="card"><table class="data-table">'
        f'<thead><tr><th>Задача</th><th>Проект</th><th>Дедлайн</th><th>Просрочка</th><th>Приоритет</th><th></th></tr></thead>'
        f'<tbody>{rows if rows else "<tr><td colspan=6><div class=empty><i class=\'bi bi-check-circle-fill\' style=\'color:#10b981\'></i><h3>Просроченных задач нет</h3><p>Отлично! Все задачи выполнены в срок</p></div></td></tr>"}</tbody>'
        f'</table></div>'
    )

    body = (
        f'<div class="ph"><div class="ph-left"><h2>Просроченные задачи</h2>'
        f'<p>Задачи с истёкшим дедлайном по всем вашим проектам</p></div></div>'
        f'{table}'
    )
    return layout(body, "Просроченные")


# ─── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    from sqlalchemy import text
    with app.app_context():
        db.create_all()
        migrations = [
            "ALTER TABLE task ADD COLUMN assignee_id INTEGER REFERENCES user(id)",
            "ALTER TABLE task ADD COLUMN description TEXT DEFAULT ''",
            "ALTER TABLE task ADD COLUMN priority VARCHAR(20) DEFAULT 'medium'",
            "ALTER TABLE task ADD COLUMN created_at DATETIME",
            "ALTER TABLE project ADD COLUMN description TEXT DEFAULT ''",
            "ALTER TABLE project ADD COLUMN created_at DATETIME",
        ]
        for sql in migrations:
            try:
                db.session.execute(text(sql))
                db.session.commit()
            except Exception:
                db.session.rollback()
    app.run(debug=True)
