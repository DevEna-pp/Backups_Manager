"""Helpers visuales para las plantillas: iconos, badges de estado y filtros."""
from datetime import datetime
from markupsafe import Markup

ICONS = {
    "dashboard": '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    "history": '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    "server": '<rect x="2" y="3" width="20" height="8" rx="2"/><rect x="2" y="13" width="20" height="8" rx="2"/><line x1="6" y1="7" x2="6.01" y2="7"/><line x1="6" y1="17" x2="6.01" y2="17"/>',
    "database": '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>',
    "logout": '<path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>',
    "play": '<polygon points="5 3 19 12 5 21 5 3"/>',
    "download": '<path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    "check": '<polyline points="20 6 9 17 4 12"/>',
    "x": '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    "alert": '<path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    "disk": '<line x1="22" y1="12" x2="2" y2="12"/><path d="M5.45 5.11L2 12v6a2 2 0 002 2h16a2 2 0 002-2v-6l-3.45-6.89A2 2 0 0016.76 4H7.24a2 2 0 00-1.79 1.11z"/><line x1="6" y1="16" x2="6.01" y2="16"/><line x1="10" y1="16" x2="10.01" y2="16"/>',
    "trash": '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 01-2 2H8a2 2 0 01-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 011-1h4a1 1 0 011 1v2"/>',
    "plus": '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    "pause": '<rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/>',
    "zap": '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
    "file": '<path d="M13 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V9z"/><polyline points="13 2 13 9 20 9"/>',
    "back": '<line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/>',
    "terminal": '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
    "retry": '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 11-2.12-9.36L23 10"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 010 2.83 2 2 0 01-2.83 0l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-2 2 2 2 0 01-2-2v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83 0 2 2 0 010-2.83l.06-.06a1.65 1.65 0 00.33-1.82 1.65 1.65 0 00-1.51-1H3a2 2 0 01-2-2 2 2 0 012-2h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 010-2.83 2 2 0 012.83 0l.06.06a1.65 1.65 0 001.82.33H9a1.65 1.65 0 001-1.51V3a2 2 0 012-2 2 2 0 012 2v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 012.83 0 2 2 0 010 2.83l-.06.06a1.65 1.65 0 00-.33 1.82V9a1.65 1.65 0 001.51 1H21a2 2 0 012 2 2 2 0 01-2 2h-.09a1.65 1.65 0 00-1.51 1z"/>',
    "menu": '<line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="18" x2="21" y2="18"/>',
}

_GREEN = "bg-emerald-500/10 text-emerald-300 ring-emerald-500/25"
_AMBER = "bg-amber-500/10 text-amber-300 ring-amber-500/25"
_RED = "bg-red-500/10 text-red-300 ring-red-500/25"
_SKY = "bg-sky-500/10 text-sky-300 ring-sky-500/25"
_SLATE = "bg-slate-500/10 text-slate-300 ring-slate-500/25"

STATUS = {
    "success": ("Exitoso", _GREEN, "bg-emerald-400"),
    "ok": ("Al día", _GREEN, "bg-emerald-400"),
    "warning": ("Con aviso", _AMBER, "bg-amber-400"),
    "stale": ("Atrasado", _AMBER, "bg-amber-400"),
    "failed": ("Falló", _RED, "bg-red-400"),
    "running": ("En curso", _SKY, "bg-sky-400"),
    "pending": ("En cola", _SLATE, "bg-slate-400"),
    "never": ("Sin respaldos", _SLATE, "bg-slate-400"),
    "paused": ("Pausada", _SLATE, "bg-slate-500"),
}

CELLS = {
    "success": "bg-emerald-500",
    "warning": "bg-amber-400",
    "failed": "bg-red-500",
}

MODES = {
    "ssh_dump": "MySQL por SSH",
    "direct_dump": "MySQL directo",
    "sqlserver": "SQL Server",
}


def icon(name, cls="h-5 w-5"):
    return Markup(
        f'<svg class="{cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        f'{ICONS.get(name, "")}</svg>'
    )


_AMBER = "#f5b301"
_TUX = (
    # cuerpo y cabeza
    '<ellipse cx="32" cy="33" rx="15" ry="22" fill="none" stroke="currentColor" stroke-width="2.6"/>'
    # panza
    '<path d="M32 27C25 29 22 38 23.5 47C25 53 29 55 32 55C35 55 39 53 40.5 47C42 38 39 29 32 27Z" '
    'fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/>'
    # alas
    '<path d="M18.5 26C9 37 10 47 15 54" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/>'
    '<path d="M45.5 26C55 37 54 47 49 54" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/>'
    # ojos
    '<circle cx="26.5" cy="19" r="3" fill="none" stroke="currentColor" stroke-width="2"/>'
    '<circle cx="37.5" cy="19" r="3" fill="none" stroke="currentColor" stroke-width="2"/>'
    '<circle cx="27" cy="19.4" r="1.1" fill="currentColor"/><circle cx="37" cy="19.4" r="1.1" fill="currentColor"/>'
    # pico y patas
    f'<path d="M26.5 24.5Q32 21.5 37.5 24.5Q32 31 26.5 24.5Z" fill="{_AMBER}" stroke="{_AMBER}" stroke-width="1.2" stroke-linejoin="round"/>'
    f'<path d="M14 59Q20 52.5 28 58.5Q21 62 14 59Z" fill="none" stroke="{_AMBER}" stroke-width="2.4" stroke-linejoin="round"/>'
    f'<path d="M50 59Q44 52.5 36 58.5Q43 62 50 59Z" fill="none" stroke="{_AMBER}" stroke-width="2.4" stroke-linejoin="round"/>'
)
_WIN_BLUE = "#2f9bf0"
_WINDOWS = (
    f'<rect x="2.5" y="2.5" width="9.3" height="9.3" rx="0.6" fill="{_WIN_BLUE}"/>'
    f'<rect x="12.7" y="2.5" width="8.8" height="9.3" rx="0.6" fill="{_WIN_BLUE}"/>'
    f'<rect x="2.5" y="12.7" width="9.3" height="8.8" rx="0.6" fill="{_WIN_BLUE}"/>'
    f'<rect x="12.7" y="12.7" width="8.8" height="8.8" rx="0.6" fill="{_WIN_BLUE}"/>'
)
_OS_SIZES = {"sm": "h-4 w-4", "md": "h-6 w-6", "lg": "h-9 w-9"}


def os_logo(os_name, size="sm"):
    """Logo vectorial sin fondo: pingüino de líneas para Linux y las cuatro ventanas para Windows."""
    cls = _OS_SIZES.get(size, _OS_SIZES["sm"])
    if os_name == "windows":
        body, view, label, color = _WINDOWS, "0 0 24 24", "Windows", ""
    else:
        body, view, label, color = _TUX, "0 0 64 64", "Linux", " text-slate-300"
    return Markup(
        f'<svg class="shrink-0 {cls}{color}" viewBox="{view}" role="img" aria-label="{label}">'
        f'<title>{label}</title>{body}</svg>'
    )


def badge(status):
    label, cls, dot = STATUS.get(status, (str(status), _SLATE, "bg-slate-400"))
    pulse = " animate-pulse" if status == "running" else ""
    return Markup(
        f'<span class="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium '
        f'ring-1 ring-inset {cls}"><span class="h-1.5 w-1.5 rounded-full {dot}{pulse}"></span>{label}</span>'
    )


def cell(status):
    return CELLS.get(status, "bg-slate-700/60")


def ago(dt):
    if not dt:
        return "nunca"
    s = int((datetime.now() - dt).total_seconds())
    if s < 60:
        return "hace un momento"
    if s < 3600:
        return f"hace {s // 60} min"
    if s < 86400:
        return f"hace {s // 3600} h"
    return f"hace {s // 86400} d"


def filesize(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def dur(seconds):
    s = int(seconds or 0)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h} h {m} min"
    if m:
        return f"{m} min {s} s"
    return f"{s} s"


def fmtlabel(fmt):
    return {"sql": "Solo .sql", "bak": "Solo .bak", "both": ".sql y .bak"}.get(fmt or "sql", "Solo .sql")


def modelabel(mode):
    return MODES.get(mode, mode)


def init_ui(app):
    from models import Backup

    app.jinja_env.globals.update(icon=icon, badge=badge, cell=cell, os_logo=os_logo)
    app.add_template_filter(ago, "ago")
    app.add_template_filter(filesize, "filesize")
    app.add_template_filter(dur, "dur")
    app.add_template_filter(modelabel, "modelabel")
    app.add_template_filter(fmtlabel, "fmtlabel")

    @app.context_processor
    def _inject():
        try:
            running = Backup.query.filter(Backup.status.in_(("pending", "running"))).count()
        except Exception:
            running = 0
        return {"running_count": running, "now": datetime.now()}
