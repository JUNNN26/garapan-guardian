#!/usr/bin/env python3
import os
import json
import threading
import time
from datetime import datetime, date, timezone, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from zoneinfo import ZoneInfo
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError
from urllib.parse import urlencode

APP_NAME = "Garapan Guardian"
DATA_FILE = os.environ.get("DATA_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)) or ".", "data.json"))
PORT = int(os.environ.get("PORT", "8080"))
GITHUB_REPO = os.environ.get("GITHUB_REPO", "JUNNN26/garapan-guardian")
JAKARTA = ZoneInfo("Asia/Jakarta")
MAX_BODY = 16 * 1024
DEFAULT_TASKS = [
    "Daily check-in quests",
    "Discord events sweep",
    "X engage missions",
    "Claim free rewards",
    "History short video",
    "Review tomorrow's deadlines",
]
LOCK = threading.RLock()
STATE = None

def jakarta_now():
    return datetime.now(JAKARTA)

def today_str():
    return jakarta_now().date().isoformat()

def empty_state(d=None):
    d = d or today_str()
    return {
        "date": d,
        "tasks": [{"id": i + 1, "title": t, "done": False, "custom": False} for i, t in enumerate(DEFAULT_TASKS)],
        "history": [],
    }

def load_state():
    global STATE
    with LOCK:
        if STATE is not None:
            return STATE
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                STATE = json.load(f)
        except FileNotFoundError:
            STATE = empty_state()
        except Exception:
            STATE = empty_state()
        STATE = rollover(STATE, today_str())
        return STATE

def save_state(state):
    with LOCK:
        tmp = DATA_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, DATA_FILE)

def rollover(state, today):
    with LOCK:
        if state.get("date") == today:
            return state
        prev = state.get("date")
        tasks = state.get("tasks", [])
        defaults = [t for t in tasks if not t.get("custom")]
        customs = [t for t in tasks if t.get("custom")]
        if prev and all(t.get("done") for t in defaults):
            history = state.get("history", [])
            if prev not in history:
                history.append(prev)
        else:
            history = state.get("history", [])
        next_id = max([t.get("id", 0) for t in customs] + [len(DEFAULT_TASKS)]) + 1
        new_tasks = [{"id": i + 1, "title": t, "done": False, "custom": False} for i, t in enumerate(DEFAULT_TASKS)]
        for t in customs:
            new_tasks.append({"id": next_id, "title": t.get("title", ""), "done": False, "custom": True})
            next_id += 1
        state["date"] = today
        state["tasks"] = new_tasks
        state["history"] = history
        save_state(state)
        return state

def streak(history, today=None):
    today = today or today_str()
    hist = sorted(set(history or []))
    d = datetime.fromisoformat(today).date()
    y = d - timedelta(days=1)
    yiso = y.isoformat()
    count = 0
    if today in hist:
        count = 1
        cursor = d
        while True:
            cursor -= timedelta(days=1)
            if cursor.isoformat() in hist:
                count += 1
            else:
                break
    elif yiso in hist:
        count = 1
        cursor = y
        while True:
            cursor -= timedelta(days=1)
            if cursor.isoformat() in hist:
                count += 1
            else:
                break
    return count

def progress(tasks):
    if not tasks:
        return 0
    done = sum(1 for t in tasks if t.get("done"))
    return round(100 * done / len(tasks))

def nudge(hour, pct):
    if pct == 100:
        return "All clear, guardian. Garapan looks sharp today. Rest well."
    if hour < 11:
        base = "Morning spark, guardian. Garapan awaits your first mark."
    elif hour < 17:
        base = "Afternoon rhythm, guardian. Keep garapan moving forward."
    elif hour < 22:
        base = "Evening glow, guardian. Garapan is nearly wrapped."
    else:
        base = "Late watch, guardian. Garapan needs a final touch before rest."
    if pct == 0:
        return base + " Nothing checked yet."
    if pct < 100:
        return base + f" Progress at {pct}%. Close the gap."
    return base

def checklist_markdown(state):
    lines = [f"# {APP_NAME} - {state.get('date')}", ""]
    for t in state.get("tasks", []):
        box = "[x]" if t.get("done") else "[ ]"
        tag = " (custom)" if t.get("custom") else ""
        lines.append(f"- {box} {t.get('title','')}{tag}")
    lines.append("")
    lines.append(f"Streak: {streak(state.get('history', []), state.get('date'))} day(s)")
    return "\n".join(lines)

def validate_title(s):
    if not isinstance(s, str):
        return False, "title must be a string"
    t = s.strip()
    if not t:
        return False, "title is empty"
    if len(t) > 80:
        return False, "title too long"
    return True, t

class SpriteCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.data = None
        self.ts = 0

    def fetch(self):
        now = time.time()
        with self.lock:
            if self.data is not None and now - self.ts < 60:
                return self.data
        result = {"github": None, "error": None}
        urls = ["http://sprite.internal/v1/gateway/list?provider=github", "https://api.sprites.dev/v1/gateway/list?provider=github"]
        for u in urls:
            try:
                req = Request(u, headers={"Accept": "application/json"})
                with urlopen(req, timeout=4) as r:
                    body = r.read(1048576)
                    data = json.loads(body.decode("utf-8", "replace"))
                conns = data.get("connections", []) if isinstance(data, dict) else []
                for c in conns:
                    if c.get("provider") == "github":
                        result["github"] = c.get("gateway_base_url")
                        break
                if result["github"]:
                    break
            except Exception as e:
                result["error"] = str(e)
        with self.lock:
            self.data = result
            self.ts = now
        return result

SPRITE = SpriteCache()
LAST_SYNC = [0.0]

def connector_status():
    res = SPRITE.fetch()
    if res["github"]:
        base = res["github"]
        try:
            u = base.rstrip("/") + "/user"
            req = Request(u, headers={"Accept": "application/json"})
            with urlopen(req, timeout=4) as r:
                data = json.loads(r.read(65536).decode("utf-8", "replace"))
            login = data.get("login") or data.get("username") or "github"
            return {"connected": True, "provider": "github", "login": login}
        except Exception:
            return {"connected": False, "provider": "github", "login": None, "note": "gateway reachable, user lookup failed"}
    return {"connected": False, "provider": None, "login": None, "note": "no github gateway discovered"}

def sync_github(state):
    res = SPRITE.fetch()
    if not res["github"]:
        return {"ok": False, "error": "no github gateway discovered"}
    base = res["github"].rstrip("/")
    today = state.get("date", today_str())
    title = f"Garapan checklist - {today}"
    body = checklist_markdown(state)
    try:
        q = urlencode({"state": "open", "per_page": "50"})
        req = Request(f"{base}/repos/{GITHUB_REPO}/issues?{q}", headers={"Accept": "application/json"})
        with urlopen(req, timeout=4) as r:
            issues = json.loads(r.read(65536).decode("utf-8", "replace"))
        target = None
        for it in issues:
            if it.get("title") == title:
                target = it
                break
        if target:
            num = target.get("number")
            payload = json.dumps({"body": body}).encode("utf-8")
            req = Request(f"{base}/repos/{GITHUB_REPO}/issues/{num}", data=payload, headers={"Content-Type": "application/json", "Accept": "application/json"}, method="PATCH")
            with urlopen(req, timeout=4) as r:
                data = json.loads(r.read(65536).decode("utf-8", "replace"))
            return {"ok": True, "url": data.get("html_url") or f"{base}/{GITHUB_REPO}/issues/{num}"}
        payload = json.dumps({"title": title, "body": body}).encode("utf-8")
        req = Request(f"{base}/repos/{GITHUB_REPO}/issues", data=payload, headers={"Content-Type": "application/json", "Accept": "application/json"}, method="POST")
        with urlopen(req, timeout=4) as r:
            data = json.loads(r.read(65536).decode("utf-8", "replace"))
        return {"ok": True, "url": data.get("html_url") or f"{base}/{GITHUB_REPO}/issues"}
    except HTTPError as e:
        return {"ok": False, "error": f"http {e.code}"}
    except URLError as e:
        return {"ok": False, "error": "network error"}
    except Exception as e:
        return {"ok": False, "error": "sync failed"}

HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Garapan Guardian</title>
<style>
:root{--red:#c0392b;--green:#27ae60;--cream:#fff8e1;--ink:#2c3e50;}
* {box-sizing:border-box;}
body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:linear-gradient(135deg,#d9534f,#2ecc71);color:var(--ink);margin:0;min-height:100vh;padding:1rem;}
.sweater{border:12px solid var(--red);border-image:linear-gradient(to bottom,var(--red),var(--green)) 1;background:var(--cream);border-radius:2rem;padding:1.5rem;max-width:640px;margin:0 auto;box-shadow:0 0 0 4px var(--cream),0 0 12px rgba(0,0,0,.25);}
.sweater::before{content:"";position:absolute;inset:0;border-radius:2rem;border:2px dashed var(--red);pointer-events:none;}
h1{font-size:1.5rem;text-align:center;margin-top:0;text-transform:uppercase;letter-spacing:.12em;}
.badge{display:inline-block;background:var(--red);color:#fff;padding:.15rem .5rem;border-radius:1rem;font-size:.85rem;}
.row{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center;margin:1rem 0;}
.bar{flex:1;height:1.2rem;background:#eee;border-radius:.6rem;overflow:hidden;}
.fill{height:100%;background:var(--green);width:0%;transition:width .3s;}
.card{background:#fff;border:1px solid #ddd;border-radius:.75rem;padding:1rem;margin:.75rem 0;}
ul{list-style:none;padding:0;margin:0;}
li{display:flex;align-items:center;gap:.5rem;padding:.5rem 0;border-bottom:1px solid #f0f0f0;}
li:last-child{border-bottom:none;}
input[type=checkbox]{width:1.2rem;height:1.2rem;accent-color:var(--green);}
input[type=text]{flex:1;padding:.4rem;border:1px solid #ccc;border-radius:.4rem;}
button{background:var(--green);color:#fff;border:none;padding:.45rem .8rem;border-radius:.4rem;cursor:pointer;font-weight:600;}
button.secondary{background:#95a5a6;}
button.delete{background:#c0392b;padding:.2rem .5rem;font-size:.8rem;}
button:disabled{opacity:.6;cursor:not-allowed;}
.nudge{background:#fff3cd;border:1px dashed #e0a800;border-radius:.5rem;padding:.8rem;}
.connector{background:#e8f5e9;border:1px solid var(--green);border-radius:.5rem;padding:.8rem;}
#msg{margin-top:.75rem;min-height:1.2rem;}
.ok{color:var(--green);} .err{color:var(--red);}
svg{width:1.1rem;height:1.1rem;vertical-align:middle;}
</style>
</head>
<body>
<div class="sweater">
<h1>Garapan Guardian</h1>
<div class="row"><span id="date" class="badge"></span><span id="streak" class="badge">streak: 0</span></div>
<div class="row"><div class="bar"><div id="fill" class="fill"></div></div><span id="pct">0%</span></div>
<div class="card nudge" id="nudge">Loading...</div>
<div class="card">
<ul id="list"></ul>
<div class="row" style="margin-top:.8rem;"><input id="newtitle" type="text" placeholder="Add custom garapan task (max 80 chars)"><button id="addbtn">Add</button></div>
</div>
<div class="card connector" id="connector">Checking guardian link...</div>
<button id="syncbtn">Sync to GitHub</button>
<div id="msg"></div>
</div>
<script>
const el=id=>document.getElementById(id);
async function json(path,opts){
  const r=await fetch(path,opts);
  if(!r.ok) throw new Error("HTTP "+r.status);
  return r.json();
}
async function load(){
  const s=await json("/api/state");
  el("date").textContent=s.date;
  el("streak").textContent="streak: "+s.streak+" day(s)";
  el("fill").style.width=s.progress+"%";
  el("pct").textContent=s.progress+"%";
  el("nudge").textContent=s.nudge;
  render(s.tasks);
  const c=await json("/api/state");
  renderConnector(c.connector);
}
function render(tasks){
  const list=el("list"); list.innerHTML="";
  for(const t of tasks){
    const li=document.createElement("li");
    const cb=document.createElement("input"); cb.type="checkbox"; cb.checked=!!t.done;
    cb.onchange=()=>toggle(t.id);
    const span=document.createElement("span"); span.textContent=t.title+(t.custom?" (custom)":"");
    if(t.done){span.style.textDecoration="line-through";span.style.opacity=".6";}
    li.appendChild(cb); li.appendChild(span);
    if(t.custom){
      const b=document.createElement("button"); b.textContent="delete"; b.className="delete";
      b.onclick=()=>del(t.id);
      li.appendChild(b);
    }
    list.appendChild(li);
  }
}
async function toggle(id){await json("/api/toggle",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id})});load();}
async function add(){
  const v=el("newtitle").value.trim(); el("newtitle").value="";
  try{await json("/api/add",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title:v})});load();}
  catch(e){el("msg").textContent=e.message;el("msg").className="err";}
}
async function del(id){await json("/api/delete",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id})});load();}
async function sync(){
  el("msg").textContent="syncing..."; el("msg").className="";
  try{const r=await json("/api/sync",{method:"POST"});el("msg").textContent=r.ok?("synced: "+(r.url||"")):("sync failed: "+(r.error||"unknown"));el("msg").className=r.ok?"ok":"err";load();}
  catch(e){el("msg").textContent="sync error";el("msg").className="err";}
}
function renderConnector(c){
  const box=el("connector");
  if(c.connected){box.innerHTML="<strong>GitHub guardian linked:</strong> "+c.login.textContent||c.login;}
  else{box.innerHTML="<strong>GitHub:</strong> not connected. "+(c.note||"");}
}
el("addbtn").onclick=add; el("newtitle").onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();add();}}; el("syncbtn").onclick=sync;
load(); setInterval(load,60000);
</script>
</body>
</html>
"""

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, code, obj, ctype="application/json"):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length > MAX_BODY:
            raise ValueError("body too large")
        return self.rfile.read(length)

    def do_GET(self):
        if self.path == "/":
            self._send(200, HTML, "text/html; charset=utf-8")
            return
        if self.path == "/healthz":
            self._send(200, {"ok": True})
            return
        if self.path == "/api/state":
            with LOCK:
                st = rollover(dict(STATE or load_state()), today_str())
            out = {
                "date": st.get("date"),
                "tasks": st.get("tasks", []),
                "progress": progress(st.get("tasks", [])),
                "streak": streak(st.get("history", []), st.get("date", today_str())),
                "nudge": nudge(jakarta_now().hour, progress(st.get("tasks", []))),
                "connector": connector_status(),
            }
            self._send(200, out)
            return
        self._send(404, {"error": "not found"})

    def do_POST(self):
        try:
            raw = self._read_body()
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            self._send(400, {"error": "invalid json"})
            return
        if self.path == "/api/toggle":
            try:
                tid = int(data.get("id"))
            except Exception:
                self._send(400, {"error": "bad id"})
                return
            with LOCK:
                st = rollover(dict(STATE or load_state()), today_str())
                for t in st.get("tasks", []):
                    if t.get("id") == tid:
                        t["done"] = not t.get("done")
                        break
                save_state(st)
            self._send(200, {"ok": True})
            return
        if self.path == "/api/add":
            ok, title = validate_title(data.get("title"))
            if not ok:
                self._send(400, {"error": title})
                return
            with LOCK:
                st = rollover(dict(STATE or load_state()), today_str())
                if sum(1 for t in st.get("tasks", []) if t.get("custom")) >= 20:
                    self._send(400, {"error": "custom task limit reached"})
                    return
                mx = max([t.get("id", 0) for t in st.get("tasks", [])] + [0])
                st.setdefault("tasks", []).append({"id": mx + 1, "title": title, "done": False, "custom": True})
                save_state(st)
            self._send(200, {"ok": True})
            return
        if self.path == "/api/delete":
            try:
                tid = int(data.get("id"))
            except Exception:
                self._send(400, {"error": "bad id"})
                return
            with LOCK:
                st = rollover(dict(STATE or load_state()), today_str())
                before = len(st.get("tasks", []))
                st["tasks"] = [t for t in st.get("tasks", []) if not (t.get("id") == tid and t.get("custom"))]
                if len(st["tasks"]) == before:
                    self._send(400, {"error": "not custom or not found"})
                    return
                save_state(st)
            self._send(200, {"ok": True})
            return
        if self.path == "/api/sync":
            if time.time() - LAST_SYNC[0] < 60:
                self._send(429, {"ok": False, "error": "sync cooldown, try again in a minute"})
                return
            LAST_SYNC[0] = time.time()
            with LOCK:
                st = rollover(dict(STATE or load_state()), today_str())
            result = sync_github(st)
            self._send(200, result)
            return
        self._send(404, {"error": "not found"})

def main():
    load_state()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == "__main__":
    main()