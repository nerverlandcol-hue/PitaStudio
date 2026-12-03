"""
PitaStudio - Un clic para salir en vivo en OBS (Kick) + TikTok LIVE Studio
y abrir los chats de Kick y TikTok.
"""
import base64
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

import webview

# ---------------------------------------------------------------- Versión / actualizaciones
VERSION = "1.0.1"
UPDATE_REPO = "nerverlandcol-hue/PitaStudio"          # "usuario/repositorio" en GitHub (releases públicos)
ASSET_NAME = "PitaStudio.exe"

try:
    import obsws_python as obsws
except ImportError:
    obsws = None

# ---------------------------------------------------------------- Win32
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

SW_RESTORE, SW_MAXIMIZE = 9, 3
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
CREATE_NO_WINDOW = 0x08000000
EnumWindowsProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def exe_of_pid(pid):
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def window_title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def window_rect(hwnd):
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def find_windows(exe_name=None, title_contains=None):
    found = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = window_title(hwnd)
        if not title:
            return True
        if title_contains and title_contains.lower() not in title.lower():
            return True
        if exe_name:
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if exe_of_pid(pid.value) != exe_name.lower():
                return True
        l, t, r, b = window_rect(hwnd)
        found.append(((r - l) * (b - t), hwnd))
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    found.sort(reverse=True)
    return [h for _, h in found]


def bring_to_front(hwnd, maximize=False):
    user32.ShowWindow(hwnd, SW_MAXIMIZE if maximize else SW_RESTORE)
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.6)


def click_at(x, y):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)


def cursor_pos():
    p = wt.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def is_running(exe_name):
    try:
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/NH"],
                             capture_output=True, text=True, creationflags=CREATE_NO_WINDOW).stdout
        return exe_name.lower() in out.lower()
    except Exception:
        return False


def resource(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


# ---------------------------------------------------------------- Config
APP_DIR = os.path.join(os.environ.get("APPDATA", "."), "PitaStudio")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
OLD_CONFIG = os.path.join(os.environ.get("APPDATA", "."), "StreamLauncher", "config.json")
os.makedirs(APP_DIR, exist_ok=True)
if not os.path.exists(CONFIG_PATH) and os.path.exists(OLD_CONFIG):
    shutil.copy(OLD_CONFIG, CONFIG_PATH)

DEFAULTS = {
    "obs_path": "", "obs_host": "localhost", "obs_port": 4455, "obs_password": "",
    "tiktok_path": "", "tiktok_wait": 20,
    "tiktok_golive": None, "tiktok_end": None, "tiktok_end_confirm": None,
    "kick_user": "", "tiktok_user": "",
    "open_chats_on_start": True, "start_obs": True, "start_tiktok": True,
    "auto_update": True,
}
CAL_KEYS = {"tiktok_golive": "Go LIVE", "tiktok_end": "Terminar LIVE", "tiktok_end_confirm": "Confirmar terminar"}


def find_first(paths):
    for p in paths:
        if p and os.path.isfile(p):
            return p
    return ""


def search_exe(roots, name, max_depth=3):
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        base = root.rstrip("\\").count("\\")
        for dirpath, dirnames, filenames in os.walk(root):
            if dirpath.count("\\") - base >= max_depth:
                dirnames[:] = []
            if name.lower() in (f.lower() for f in filenames):
                return os.path.join(dirpath, name)
    return ""


def autodetect(cfg):
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    if not os.path.isfile(cfg.get("obs_path") or ""):
        cfg["obs_path"] = find_first([os.path.join(pf, r"obs-studio\bin\64bit\obs64.exe"),
                                      r"D:\Program Files\obs-studio\bin\64bit\obs64.exe",
                                      r"D:\obs-studio\bin\64bit\obs64.exe"])
    if not os.path.isfile(cfg.get("tiktok_path") or ""):
        cfg["tiktok_path"] = search_exe(
            [os.path.join(pf, "TikTok LIVE Studio"), os.path.join(pf86, "TikTok LIVE Studio"),
             os.path.join(local, "Programs", "TikTok LIVE Studio"), os.path.join(local, "TikTok LIVE Studio"),
             r"D:\Program Files\TikTok LIVE Studio", r"D:\TikTok LIVE Studio"],
            "TikTok LIVE Studio.exe")
    return cfg


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return autodetect(cfg)


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def find_browser():
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    return find_first([
        os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
        os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"),
        os.path.join(local, r"Google\Chrome\Application\chrome.exe"),
        os.path.join(local, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
        os.path.join(pf, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
    ])


def parse_ver(s):
    nums = [int(x) for x in re.findall(r"\d+", s or "")[:3]]
    return tuple(nums + [0] * (3 - len(nums)))


def http_get(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": f"PitaStudio/{VERSION}",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def check_update():
    """Devuelve info del release más nuevo si es mayor que VERSION, si no None."""
    if not UPDATE_REPO:
        return None
    with http_get(f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest") as r:
        data = json.load(r)
    tag = data.get("tag_name", "")
    if parse_ver(tag) <= parse_ver(VERSION):
        return None
    for a in data.get("assets", []):
        if a.get("name", "").lower() == ASSET_NAME.lower():
            return {"version": tag.lstrip("vV"), "url": a["browser_download_url"],
                    "size": a.get("size", 0), "notes": (data.get("body") or "")[:600]}
    return None


OVERLAY_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:#0b0b12;font-family:'Segoe UI Variable Display','Segoe UI',sans-serif;color:#fff;overflow:hidden}
.w{display:flex;align-items:center;gap:16px;height:100%;padding:0 22px;box-sizing:border-box;
background:linear-gradient(120deg,#ff2d75,#7b2cff 60%,#25f4ee);}
.n{font-size:40px;font-weight:800;width:56px;text-align:center;animation:p 1s infinite}
.t{font-size:15px;font-weight:600;line-height:1.3}
@keyframes p{0%{transform:scale(1.25);opacity:.4}40%{transform:scale(1);opacity:1}}
</style></head><body><div class="w"><div class="n" id="n">6</div>
<div class="t">Pon el mouse sobre <b>%LABEL%</b><br>en TikTok LIVE Studio y no lo muevas</div></div>
<script>let n=6;setInterval(()=>{n=Math.max(0,n-1);document.getElementById('n').textContent=n},1000)</script>
</body></html>"""


# ---------------------------------------------------------------- Motor
class Engine:
    def __init__(self):
        self.cfg = load_config()
        self.logs = []
        self.log_id = 0
        self.busy = False
        self.obs = None
        self.lock = threading.RLock()
        self.steps = {}
        self.tiktok_live_since = None
        self.status = {"obs": "closed", "obs_live": False, "obs_time": 0, "tiktok": "closed"}
        self.update = {"available": False, "version": "", "notes": "", "state": "idle", "progress": 0,
                       "checked": False}
        self._update_info = None
        threading.Thread(target=self._poll_loop, daemon=True).start()
        threading.Thread(target=self._update_loop, daemon=True).start()

    # ---- actualizaciones
    def _update_loop(self):
        time.sleep(2)
        while True:
            try:
                info = check_update()
                if info:
                    self._update_info = info
                    if not self.update["available"]:
                        self.log(f"Nueva versión {info['version']} disponible.", "ok")
                    self.update.update(available=True, version=info["version"], notes=info["notes"])
            except Exception:
                pass
            self.update["checked"] = True
            time.sleep(30 * 60)

    def apply_update(self):
        """Descarga el nuevo .exe y lo cambia por el actual al cerrar. Devuelve True si hay que salir."""
        info = self._update_info
        if not info:
            return False
        if not getattr(sys, "frozen", False):
            self.log("La actualización solo se aplica desde el .exe.", "error")
            return False
        cur = sys.executable
        new = cur + ".new"
        self.update.update(state="downloading", progress=0)
        try:
            with http_get(info["url"], timeout=30) as r, open(new, "wb") as f:
                total = int(r.headers.get("Content-Length") or info["size"] or 0)
                done = 0
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if total:
                        self.update["progress"] = int(done * 100 / total)
            if info["size"] and os.path.getsize(new) != info["size"]:
                raise RuntimeError("la descarga quedó incompleta")
        except Exception as ex:
            self.update.update(state="error", progress=0)
            self.log(f"No se pudo descargar la actualización: {ex}", "error")
            try:
                os.remove(new)
            except OSError:
                pass
            return False
        bat = os.path.join(tempfile.gettempdir(), "pitastudio_update.bat")
        with open(bat, "w", encoding="oem", errors="replace") as f:
            f.write(f"""@echo off
set n=0
:retry
move /y "{new}" "{cur}" >nul 2>&1
if not errorlevel 1 goto ok
set /a n+=1
if %n% geq 60 goto fail
timeout /t 1 /nobreak >nul
goto retry
:ok
start "" "{cur}"
:fail
del "%~f0"
""")
        subprocess.Popen(["cmd", "/c", bat], creationflags=CREATE_NO_WINDOW | 0x00000008)
        self.update.update(state="restarting", progress=100)
        return True

    # ---- log
    def log(self, msg, kind="info"):
        self.log_id += 1
        self.logs.append({"id": self.log_id, "t": time.strftime("%H:%M:%S"), "msg": msg, "kind": kind})
        self.logs = self.logs[-200:]

    # ---- OBS
    def obs_connect(self, quiet=True):
        if obsws is None:
            return None
        if self.obs is not None:
            try:
                self.obs.get_version()
                return self.obs
            except Exception:
                self.obs = None
        try:
            self.obs = obsws.ReqClient(host=self.cfg["obs_host"], port=int(self.cfg["obs_port"]),
                                       password=self.cfg["obs_password"] or None, timeout=3)
            return self.obs
        except Exception as e:
            if not quiet:
                self.log(f"No conecta el WebSocket de OBS: {e}", "error")
            self.obs = None
            return None

    def _poll_loop(self):
        while True:
            try:
                with self.lock:
                    st = {"obs": "closed", "obs_live": False, "obs_time": 0, "tiktok": "closed"}
                    if is_running(os.path.basename(self.cfg["obs_path"]) or "obs64.exe"):
                        st["obs"] = "open"
                        cl = self.obs_connect()
                        if cl:
                            try:
                                s = cl.get_stream_status()
                                st["obs"] = "connected"
                                st["obs_live"] = bool(s.output_active)
                                st["obs_time"] = int(s.output_duration / 1000) if s.output_active else 0
                            except Exception:
                                self.obs = None
                    if is_running(os.path.basename(self.cfg["tiktok_path"]) or "TikTok LIVE Studio.exe"):
                        st["tiktok"] = "open"
                    else:
                        self.tiktok_live_since = None
                    self.status = st
            except Exception:
                pass
            time.sleep(1.5)

    def start_obs(self):
        path = self.cfg["obs_path"]
        if not is_running(os.path.basename(path) or "obs64.exe"):
            if not os.path.isfile(path):
                self.log("No encuentro OBS. Selecciona obs64.exe en Ajustes.", "error")
                return False
            self.log("Abriendo OBS y arrancando la transmisión…")
            subprocess.Popen([path, "--startstreaming", "--disable-shutdown-check"], cwd=os.path.dirname(path))
            return True
        cl = self.obs_connect(quiet=False)
        if not cl:
            self.log("OBS está abierto pero el WebSocket no conecta. Actívalo en OBS → Herramientas → "
                     "Ajustes del servidor WebSocket y pon la contraseña en Ajustes.", "error")
            return False
        try:
            if cl.get_stream_status().output_active:
                self.log("OBS ya estaba transmitiendo.")
            else:
                cl.start_stream()
                self.log("OBS: transmisión iniciada en Kick.", "ok")
            return True
        except Exception as e:
            self.log(f"Error iniciando OBS: {e}", "error")
            return False

    def stop_obs(self):
        cl = self.obs_connect(quiet=False)
        if not cl:
            self.log("No pude conectar a OBS para detener.", "error")
            return False
        try:
            if cl.get_stream_status().output_active:
                cl.stop_stream()
                self.log("OBS: transmisión detenida.", "ok")
            else:
                self.log("OBS no estaba transmitiendo.")
            return True
        except Exception as e:
            self.log(f"Error deteniendo OBS: {e}", "error")
            return False

    # ---- TikTok
    def tiktok_window(self):
        exe = os.path.basename(self.cfg["tiktok_path"]) or "TikTok LIVE Studio.exe"
        wins = find_windows(exe_name=exe) or find_windows(title_contains="TikTok LIVE Studio")
        return wins[0] if wins else None

    def click_relative(self, key):
        label = CAL_KEYS[key]
        rel = self.cfg.get(key)
        if not rel:
            self.log(f"No has calibrado el botón '{label}' de TikTok (Ajustes → Calibrar).", "error")
            return False
        hwnd = self.tiktok_window()
        if not hwnd:
            self.log("No encuentro la ventana de TikTok LIVE Studio.", "error")
            return False
        bring_to_front(hwnd, maximize=True)
        l, t, _, _ = window_rect(hwnd)
        click_at(l + rel[0], t + rel[1])
        self.log(f"Clic en '{label}' de TikTok LIVE Studio.")
        return True

    def start_tiktok(self):
        path = self.cfg["tiktok_path"]
        if not is_running(os.path.basename(path) or "TikTok LIVE Studio.exe"):
            if not os.path.isfile(path):
                self.log("No encuentro TikTok LIVE Studio. Selecciona el .exe en Ajustes.", "error")
                return False
            self.log(f"Abriendo TikTok LIVE Studio (espero {self.cfg['tiktok_wait']} s)…")
            subprocess.Popen([path], cwd=os.path.dirname(path))
            for _ in range(60):
                if self.tiktok_window():
                    break
                time.sleep(1)
            time.sleep(int(self.cfg["tiktok_wait"]))
        if self.click_relative("tiktok_golive"):
            self.tiktok_live_since = time.time()
            self.log("TikTok: se pulsó 'Go LIVE'.", "ok")
            return True
        return False

    def stop_tiktok(self):
        if not self.click_relative("tiktok_end"):
            return False
        if self.cfg.get("tiktok_end_confirm"):
            time.sleep(1.5)
            self.click_relative("tiktok_end_confirm")
        self.tiktok_live_since = None
        self.log("TikTok: se pidió terminar el LIVE.", "ok")
        return True

    # ---- chats
    def open_chats(self, only=None):
        browser = find_browser()
        if not browser:
            self.log("No encontré Edge, Chrome ni Brave para abrir los chats.", "error")
            return False
        kick = (self.cfg["kick_user"] or "").strip().lstrip("@")
        tt = (self.cfg["tiktok_user"] or "").strip().lstrip("@")
        sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        w, h = 420, sh - 60
        profile = os.path.join(APP_DIR, "browser-profile")
        targets = []
        if only in (None, "kick"):
            if kick:
                targets.append(("Kick", f"https://kick.com/popout/{kick}/chat", sw - 2 * w))
            else:
                self.log("Pon tu usuario de Kick en Ajustes.", "error")
        if only in (None, "tiktok"):
            if tt:
                targets.append(("TikTok", f"https://www.tiktok.com/@{tt}/live", sw - w))
            else:
                self.log("Pon tu usuario de TikTok en Ajustes.", "error")
        for name, url, x in targets:
            subprocess.Popen([browser, f"--app={url}", f"--user-data-dir={profile}",
                              f"--window-position={x},0", f"--window-size={w},{h}",
                              "--no-first-run", "--no-default-browser-check"])
            self.log(f"Chat de {name} abierto.", "ok")
            time.sleep(1.5)
        if not targets:
            return False
        time.sleep(3)
        exe = os.path.basename(browser).lower()
        for name, _, x in targets:
            for hwnd in find_windows(exe_name=exe, title_contains=name):
                user32.MoveWindow(hwnd, x, 0, w, h, True)
                break
        return True


# ---------------------------------------------------------------- API para la UI
class Api:
    def __init__(self, engine):
        self._e = engine
        self._win = None

    # ventana
    def minimize(self):
        self._win.minimize()

    def close(self):
        self._win.destroy()

    # estado
    def get_state(self, since=0):
        e = self._e
        st = dict(e.status)
        st["tiktok_live"] = e.tiktok_live_since is not None
        st["tiktok_time"] = int(time.time() - e.tiktok_live_since) if e.tiktok_live_since else 0
        return {"status": st, "busy": e.busy, "steps": e.steps, "update": e.update,
                "logs": [l for l in e.logs if l["id"] > since]}

    def get_config(self):
        c = dict(self._e.cfg)
        c["has_browser"] = bool(find_browser())
        c["version"] = VERSION
        return c

    def do_update(self):
        e = self._e
        if e.update["state"] in ("downloading", "restarting"):
            return False

        def job():
            if e.apply_update():
                time.sleep(1.2)
                self._win.destroy()
        threading.Thread(target=job, daemon=True).start()
        return True

    def save_config(self, data):
        cfg = self._e.cfg
        for k, v in data.items():
            if k not in DEFAULTS or k in CAL_KEYS:
                continue
            if k in ("obs_port", "tiktok_wait"):
                try:
                    v = int(v)
                except (TypeError, ValueError):
                    v = DEFAULTS[k]
            cfg[k] = v
        save_config(cfg)
        self._e.obs = None
        return True

    def pick_exe(self, title):
        r = self._win.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False,
                                         file_types=("Programa (*.exe)",))
        return os.path.normpath(r[0]) if r else ""

    def test_obs(self, host, port, password):
        e = self._e
        with e.lock:
            e.cfg.update({"obs_host": host, "obs_port": port, "obs_password": password})
            e.obs = None
            cl = e.obs_connect()
            if cl:
                return {"ok": True, "msg": f"Conectado a OBS {cl.get_version().obs_version}"}
        return {"ok": False, "msg": "No conecta. Revisa que OBS esté abierto, el WebSocket activado y la contraseña."}

    # acciones
    def _run(self, fn):
        e = self._e
        if e.busy:
            return False
        e.busy = True

        def wrap():
            try:
                fn()
            except Exception as ex:
                e.log(f"Error: {ex}", "error")
            finally:
                e.busy = False
        threading.Thread(target=wrap, daemon=True).start()
        return True

    def _step(self, name, fn, enabled):
        e = self._e
        if not enabled:
            e.steps[name] = "skip"
            return
        e.steps[name] = "run"
        e.steps[name] = "done" if fn() else "error"

    def start_all(self):
        e = self._e

        def job():
            e.steps = {"obs": "wait", "tiktok": "wait", "chats": "wait"}
            e.log("Saliendo en vivo…", "live")

            def obs():
                with e.lock:
                    return e.start_obs()
            self._step("obs", obs, e.cfg["start_obs"])
            self._step("tiktok", e.start_tiktok, e.cfg["start_tiktok"])
            self._step("chats", e.open_chats, e.cfg["open_chats_on_start"])
            e.log("¡Listo!", "live")
        return self._run(job)

    def stop_all(self):
        e = self._e

        def job():
            e.steps = {}
            if e.cfg["start_obs"]:
                with e.lock:
                    e.stop_obs()
            if e.cfg["start_tiktok"]:
                e.stop_tiktok()
        return self._run(job)

    def open_chats(self, only=None):
        threading.Thread(target=lambda: self._e.open_chats(only), daemon=True).start()
        return True

    def calibrate(self, key):
        e = self._e
        if key not in CAL_KEYS:
            return {"ok": False, "msg": "Botón desconocido"}
        hwnd = e.tiktok_window()
        if not hwnd:
            return {"ok": False, "msg": "Abre primero TikTok LIVE Studio."}
        bring_to_front(hwnd, maximize=True)
        ov = webview.create_window("Calibrar", html=OVERLAY_HTML.replace("%LABEL%", CAL_KEYS[key]),
                                   width=470, height=96, x=30, y=30, frameless=True, on_top=True,
                                   resizable=False, focus=False, background_color="#0b0b12")
        time.sleep(6.3)
        x, y = cursor_pos()
        l, t, _, _ = window_rect(hwnd)
        e.cfg[key] = [x - l, y - t]
        save_config(e.cfg)
        try:
            ov.destroy()
        except Exception:
            pass
        e.log(f"Calibrado '{CAL_KEYS[key]}' en ({x - l}, {y - t}).", "ok")
        try:
            self._win.restore()
            self._win.show()
        except Exception:
            pass
        return {"ok": True, "pos": e.cfg[key]}


def main():
    engine = Engine()
    api = Api(engine)
    with open(resource("ui.html"), "r", encoding="utf-8") as f:
        html = f.read()
    for key, name in (("%LOGO%", "logo_ps.png"), ("%LOGO_P%", "logo_p.png"), ("%LOGO_S%", "logo_s.png")):
        try:
            with open(resource(os.path.join("assets", name)), "rb") as f:
                html = html.replace(key, "data:image/png;base64," + base64.b64encode(f.read()).decode())
        except OSError:
            html = html.replace(key, "")
    win =webview.create_window("PitaStudio", html=html, js_api=api, width=1060, height=700,
                                min_size=(940, 640), frameless=True, easy_drag=False,
                                background_color="#07070c")
    api._win = win

    def close_native_splash():
        # imagen de carga que muestra el .exe mientras se descomprime (PyInstaller --splash)
        try:
            import pyi_splash
            if pyi_splash.is_alive():
                pyi_splash.close()
        except Exception:
            pass
        # al cerrarse la imagen de carga Windows deja la app detrás: traerla al frente
        try:
            exe = os.path.basename(sys.executable)
            for hwnd in find_windows(exe_name=exe, title_contains="PitaStudio"):
                pid = wt.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value == os.getpid():
                    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)   # topmost
                    bring_to_front(hwnd)
                    user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002)   # quitar topmost
                    break
        except Exception:
            pass
    win.events.loaded += close_native_splash
    webview.start(gui="edgechromium", debug=False)


if __name__ == "__main__":
    main()
