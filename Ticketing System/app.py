#!/usr/bin/env python3
"""Local security request workflow. Python 3.10+, no third-party dependencies."""
import argparse, csv, getpass, hashlib, hmac, html, io, os, secrets, sqlite3, ssl, time
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlsplit, urlencode

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("PORTAL_DATA", ROOT / "data"))
DB = DATA / "portal.db"
ROLES = {"it_support": "IT Support", "infosec": "InfoSec", "infra_security": "Infra Security"}
STATUS = {"review": ("Pending InfoSec", "amber"), "implementation": ("Pending Infra", "blue"), "completed": ("Completed", "green")}
FIELDS = [
    ("requester", "Employee / requester name", 120), ("department", "Department / branch", 120),
    ("email", "Employee email", 180), ("service", "Application / service / resource", 180),
    ("source", "Source IP / user / device", 250), ("destination", "Destination / URL / resource", 250),
    ("ports", "Port / protocol (if applicable)", 120), ("reason", "Business justification", 2000),
    ("details", "Additional details / reference", 2000)
]
REQUIRED = {"requester", "department", "service", "reason"}
TYPES = ("Firewall / network access", "Web / URL access", "VPN / remote access", "Application access", "Other")
def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def e(v): return html.escape(str(v if v is not None else ""), quote=True)
def pretty(t): return t.replace("T"," ").replace("+00:00"," UTC") if t else "—"
def digest(p, salt): return hashlib.pbkdf2_hmac("sha256", p.encode(), bytes.fromhex(salt), 600_000).hex()
def token_hash(t): return hashlib.sha256(t.encode()).hexdigest()
@contextmanager
def db():
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        yield c
        c.commit()
    except:
        c.rollback()
        raise
    finally: c.close()

def init():
    DATA.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY,role TEXT UNIQUE NOT NULL,salt TEXT NOT NULL,pwhash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,username TEXT NOT NULL REFERENCES users(username),csrf TEXT NOT NULL,expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY AUTOINCREMENT,category TEXT NOT NULL,requester TEXT NOT NULL,department TEXT NOT NULL,email TEXT NOT NULL,service TEXT NOT NULL,source TEXT NOT NULL,destination TEXT NOT NULL,ports TEXT NOT NULL,reason TEXT NOT NULL,details TEXT NOT NULL,created_by TEXT NOT NULL,created_at TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN ('review','implementation','completed')),decision TEXT CHECK(decision IN ('approved','rejected')),reviewer TEXT,review_note TEXT,reviewed_at TEXT,implementer TEXT,implementation_note TEXT,completed_at TEXT);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT,ticket_id INTEGER NOT NULL REFERENCES tickets(id),actor TEXT NOT NULL,role TEXT NOT NULL,action TEXT NOT NULL,note TEXT NOT NULL,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS login_attempts(key TEXT PRIMARY KEY,count INTEGER NOT NULL,until INTEGER NOT NULL);
        """)
    if os.name != "nt":
        DATA.chmod(0o700)
        DB.chmod(0o600)
def configure(role=None):
    init()
    for r in ([role] if role else ROLES):
        with db() as c: exists = c.execute("SELECT username FROM users WHERE role=?", (r,)).fetchone()
        if exists and not role:
            print(ROLES[r] + " already configured."); continue
        print("\nSet password for", ROLES[r], "(username:", r + ")")
        while True:
            p = getpass.getpass("Password (12+ characters): ")
            if len(p) < 12: print("Use at least 12 characters."); continue
            if p != getpass.getpass("Confirm password: "): print("Passwords differ."); continue
            break
        salt = secrets.token_hex(16)
        with db() as c:
            c.execute("INSERT INTO users VALUES(?,?,?,?) ON CONFLICT(username) DO UPDATE SET salt=excluded.salt,pwhash=excluded.pwhash",(r,r,salt,digest(p,salt)))
            c.execute("DELETE FROM sessions WHERE username=?", (r,))
        print("Saved.")

def pill(status): 
    label, color = STATUS[status]
    return f'<span class="pill {color}"><i></i>{label}</span>'
def idlabel(i): return f"SR-{i:05d}"
def decision(t):
    return {"approved":"Approved · Enable", "rejected":"Rejected · Disable"}.get(t["decision"],"Awaiting review")
def hidden(csrf): return f'<input type="hidden" name="csrf" value="{e(csrf)}">'
def layout(title, body, user=None, active=""):
    nav = ""
    if user:
        nav = f'''<aside class="sidebar"><a class="brand" href="/"><span class="logo">SR</span><span>Security Requests<small>Internal workflow</small></span></a><div class="nav-label">WORKSPACE</div>
        <a class="nav {'selected' if active=='home' else ''}" href="/">◫ &nbsp; Dashboard</a>
        <a class="nav {'selected' if active=='queue' else ''}" href="/?mine=1">▤ &nbsp; My work queue</a>
        {'<a class="nav '+('selected' if active=='new' else '')+'" href="/new">＋ &nbsp; New request</a>' if user['role']=='it_support' else ''}
        <a class="nav" href="/export">↓ &nbsp; Export CSV</a>
        <div class="sidebar-bottom"><div class="avatar">{e(ROLES[user['role']][:2].upper())}</div><div><b>{e(ROLES[user['role']])}</b><small>{e(user['username'])}</small></div></div>
        <form action="/logout" method="post">{hidden(user['csrf'])}<button class="signout">Sign out</button></form></aside>'''
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(title)} | Security Requests</title><link rel="stylesheet" href="/style.css"></head><body class="{'app' if user else 'login'}">{nav}<main class="{'main' if user else 'login-main'}">{body}</main></body></html>'''
def banner(msg): return f'<div class="notice">{e(msg)}</div>' if msg else ""
def login_page(msg=""):
    return layout("Sign in",f'''<div class="login-panel"><div class="intro"><div class="logo large">SR</div><h1>Security requests,<br>under control.</h1><p>One secure workflow from request to review to implementation.</p><div class="login-steps"><div><b>01</b> IT Support submits</div><div><b>02</b> InfoSec decides</div><div><b>03</b> Infra Security completes</div></div></div><section class="login-form"><small class="eyebrow">INTERNAL ACCESS</small><h2>Welcome back</h2><p class="muted">Sign in with your assigned team account.</p>{banner(msg)}<form method="post" action="/login"><label>Username<input name="username" autocomplete="username" required maxlength="80"></label><label>Password<input type="password" name="password" autocomplete="current-password" required maxlength="512"></label><button class="primary full">Sign in</button></form><p class="footnote">Authorized personnel only</p></section></div>''')
def role_note(role):
    return {"it_support":"Submit new requests and track their progress.","infosec":"Review pending requests and record your decision.","infra_security":"Implement approved or rejected decisions and close tickets."}[role]
def dashboard(u,q):
    role=u["role"]; mine=q.get("mine",[""])[0]=="1"; search=q.get("q",[""])[0][:120]; filter_status=q.get("status",[""])[0]
    with db() as c:
        totals={x["status"]:x["n"] for x in c.execute("SELECT status,count(*) n FROM tickets GROUP BY status")}
        clauses=[]; args=[]
        if mine:
            if role=="it_support": clauses.append("created_by=?"); args.append(u["username"])
            else: clauses.append("status=?"); args.append("review" if role=="infosec" else "implementation")
        if filter_status in STATUS: clauses.append("status=?"); args.append(filter_status)
        if search:
            clauses.append("(requester LIKE ? OR service LIKE ? OR department LIKE ? OR printf('SR-%05d',id) LIKE ?)"); args += ["%"+search+"%"]*4
        tickets=c.execute("SELECT * FROM tickets"+(" WHERE "+" AND ".join(clauses) if clauses else "")+" ORDER BY id DESC",args).fetchall()
    cards="".join(f'<a class="stat" href="/?status={key}"><div class="stat-label"><span class="dot {color}"></span>{label}</div><strong>{totals.get(key,0)}</strong><small>View requests ›</small></a>' for key,(label,color) in STATUS.items())
    rows="".join(f'''<tr><td><a class="ticket-id" href="/ticket/{t['id']}">{idlabel(t['id'])}</a><small>{e(t['category'])}</small></td><td><b>{e(t['service'])}</b><small>{e(t['requester'])} · {e(t['department'])}</small></td><td>{pill(t['status'])}</td><td>{e(decision(t))}</td><td>{e(pretty(t['created_at']))}</td><td><a class="view" href="/ticket/{t['id']}">View →</a></td></tr>''' for t in tickets)
    options='<option value="">All statuses</option>'+''.join(f'<option value="{k}" {"selected" if filter_status==k else ""}>{v[0]}</option>' for k,v in STATUS.items())
    return layout("Dashboard",f'''<header class="page-head"><div><small class="eyebrow">{e(ROLES[role])} PORTAL</small><h1>{'My work queue' if mine else 'Dashboard'}</h1><p>{e(role_note(role))}</p></div>{'<a class="primary" href="/new">＋ New request</a>' if role=='it_support' else ''}</header>
    <section class="stats"><a class="stat" href="/"><div class="stat-label">All requests</div><strong>{sum(totals.values())}</strong><small>View all requests ›</small></a>{cards}</section>
    <div class="workflow"><div><span>1</span><b>IT Support</b><small>Submit request</small></div><em>→</em><div><span>2</span><b>InfoSec</b><small>Approve / reject</small></div><em>→</em><div><span>3</span><b>Infra Security</b><small>Enable / disable & close</small></div></div>
    <section class="panel"><div class="panel-head"><div><h2>{'Assigned work' if mine else 'Requests'}</h2><p class="muted">{len(tickets)} matching ticket(s)</p></div><form class="filters" method="get" action="/">{'<input type="hidden" name="mine" value="1">' if mine else ''}<input aria-label="Search requests" name="q" placeholder="Search ticket, employee, service…" value="{e(search)}"><select name="status" aria-label="Filter status">{options}</select><button class="secondary">Filter</button></form></div><div class="table-wrap"><table><thead><tr><th>Ticket</th><th>Request</th><th>Status</th><th>Decision / action</th><th>Created</th><th></th></tr></thead><tbody>{rows or '<tr><td colspan="6" class="empty">No requests found.</td></tr>'}</tbody></table></div></section>''',u,"queue" if mine else "home")

def new_page(u, vals=None, msg=""):
    vals=vals or {}
    fields=[]
    for k,label,n in FIELDS:
        req="required" if k in REQUIRED else ""
        field=f'<textarea name="{k}" maxlength="{n}" {req} rows="4">{e(vals.get(k,""))}</textarea>' if k in ("reason","details") else f'<input name="{k}" maxlength="{n}" {req} value="{e(vals.get(k,""))}">'
        fields.append(f'<label class="{"wide" if k in ("reason","details") else ""}">{e(label)} {"<span class=required>*</span>" if req else ""}{field}</label>')
    options="".join(f'<option {"selected" if vals.get("category")==x else ""}>{e(x)}</option>' for x in TYPES)
    return layout("New request",f'''<a class="back" href="/">← Back to dashboard</a><header class="page-head"><div><small class="eyebrow">IT SUPPORT</small><h1>New security request</h1><p>Submit the access request for InfoSec review.</p></div></header>
    <section class="panel form-panel">{banner(msg)}<form method="post" action="/new">{hidden(u['csrf'])}<div class="form-grid"><label class="wide">Request category <span class="required">*</span><select name="category">{options}</select></label>{''.join(fields)}</div><div class="form-actions"><a class="secondary" href="/">Cancel</a><button class="primary">Submit to InfoSec →</button></div></form></section>''',u,"new")
def ticket_page(u,t,events,msg=""):
    fields="".join(f'<div><small>{e(label)}</small><p>{e(t[k]) or "—"}</p></div>' for k,label,_ in FIELDS)
    timeline="".join(f'<div class="event"><span class="event-dot"></span><div><b>{e(a["action"])}</b><small>{e(ROLES[a["role"]])} · {e(a["actor"])} · {e(pretty(a["created_at"]))}</small><p>{e(a["note"])}</p></div></div>' for a in events)
    action=""
    if u["role"]=="infosec" and t["status"]=="review":
        action=f'''<section class="panel action-panel"><h2>InfoSec decision</h2><p>Approve to instruct Infra to enable access. Reject to instruct Infra to disable or deny access.</p>{banner(msg)}<form method="post" action="/ticket/{t['id']}/review">{hidden(u['csrf'])}<label>Decision remarks <span class="required">*</span><textarea name="note" required maxlength="2000" rows="4" placeholder="Record justification…"></textarea></label><div class="form-actions"><button name="decision" value="rejected" class="danger">Reject · Disable</button><button name="decision" value="approved" class="primary">Approve · Enable</button></div></form></section>'''
    if u["role"]=="infra_security" and t["status"]=="implementation":
        verb="Enable" if t["decision"]=="approved" else "Disable / deny"
        action=f'''<section class="panel action-panel"><h2>Implementation</h2><div class="notice">Required action: <b>{verb} access</b></div><p>Perform the action on the appropriate system before closing this ticket.</p>{banner(msg)}<form method="post" action="/ticket/{t['id']}/complete">{hidden(u['csrf'])}<label>Implementation / verification notes <span class="required">*</span><textarea name="note" required maxlength="2000" rows="4" placeholder="Record what was done and how it was verified…"></textarea></label><label class="check"><input type="checkbox" name="confirmed" value="yes" required> I confirm the required action has been completed.</label><div class="form-actions"><button class="primary">Mark as completed</button></div></form></section>'''
    return layout(idlabel(t["id"]),f'''<a class="back" href="/">← Back to dashboard</a><header class="page-head"><div><small class="eyebrow">{idlabel(t['id'])} · {e(t['category'])}</small><h1>{e(t['service'])}</h1><p>Submitted {e(pretty(t['created_at']))} by {e(t['created_by'])}</p></div>{pill(t['status'])}</header>
    <div class="detail-grid"><div><section class="panel detail"><h2>Request details</h2><div class="detail-fields">{fields}</div></section>{action}</div><div><section class="panel summary"><h2>Workflow status</h2><div><small>InfoSec decision</small><b>{e(decision(t))}</b><p>{e(t['review_note'] or 'No decision recorded yet.')}</p></div><div><small>Infra implementation</small><b>{'Completed' if t['status']=='completed' else 'Not completed'}</b><p>{e(t['implementation_note'] or 'Awaiting implementation.')}</p></div></section><section class="panel history"><h2>Activity history</h2>{timeline}</section></div></div>''',u)

class Handler(BaseHTTPRequestHandler):
    server_version="SecurityPortal"
    sys_version=""
    def log_message(self, fmt,*a): print(f"{self.client_address[0]} {fmt%a}",flush=True)
    def respond(self, status, body, typ="text/html; charset=utf-8", headers=()):
        data=body.encode("utf-8") if isinstance(body,str) else body
        self.send_response(status)
        for k,v in [("Content-Type",typ),("Content-Length",str(len(data))),("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),("X-Frame-Options","DENY"),("Referrer-Policy","no-referrer"),("Content-Security-Policy","default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")]+list(headers): self.send_header(k,v)
        self.end_headers()
        self.wfile.write(data)
    def redirect(self,path,cookie=None):
        self.respond(303,"",headers=[("Location",path)]+([("Set-Cookie",cookie)] if cookie else []))
    def cookie(self):
        try:
            c=SimpleCookie(self.headers.get("Cookie","")); return c["sid"].value if "sid" in c else ""
        except: return ""
    def user(self):
        tok=self.cookie()
        if not tok or len(tok)>128: return None
        with db() as c: return c.execute("SELECT u.username,u.role,s.csrf FROM sessions s JOIN users u ON s.username=u.username WHERE s.token=? AND expires>?",(token_hash(tok),int(time.time()))).fetchone()
    def cookie_header(self,value,age):
        return f"sid={value}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict"+("; Secure" if self.server.secure else "")
    def failure(self,status,msg,u=None): self.respond(status,layout("Request unavailable",f'<section class="panel error"><h1>{status}</h1><p>{e(msg)}</p><a href="/">Return to portal</a></section>',u))
    def do_GET(self):
        p=urlsplit(self.path); path=p.path; q=parse_qs(p.query)
        if path=="/style.css": return self.respond(200,(ROOT/"style.css").read_bytes(),"text/css; charset=utf-8")
        u=self.user()
        if path=="/login": return self.redirect("/") if u else self.respond(200,login_page())
        if not u: return self.redirect("/login")
        if path=="/": return self.respond(200,dashboard(u,q))
        if path=="/new": return self.respond(200,new_page(u)) if u["role"]=="it_support" else self.failure(403,"Only IT Support can submit requests.",u)
        if path=="/export":
            with db() as c: rows=c.execute("SELECT * FROM tickets ORDER BY id DESC").fetchall()
            out=io.StringIO(); w=csv.writer(out)
            columns=["id","category","requester","department","email","service","source","destination","ports","reason","details","created_by","created_at","status","decision","reviewer","review_note","reviewed_at","implementer","implementation_note","completed_at"]
            w.writerow(columns)
            def safe(v):
                s=str(v or "")
                return "'"+s if s.lstrip().startswith(("=","+","-","@")) or s.startswith(("\t","\r","\n")) else s
            for t in rows: w.writerow([safe(t[k]) for k in columns])
            return self.respond(200,"\ufeff"+out.getvalue(),"text/csv; charset=utf-8",[("Content-Disposition",'attachment; filename="security-requests.csv"')])
        parts=path.strip("/").split("/")
        if len(parts)==2 and parts[0]=="ticket" and parts[1].isdigit() and len(parts[1])<15:
            with db() as c:
                t=c.execute("SELECT * FROM tickets WHERE id=?",(int(parts[1]),)).fetchone()
                history=c.execute("SELECT * FROM audit WHERE ticket_id=? ORDER BY id",(int(parts[1]),)).fetchall()
            return self.respond(200,ticket_page(u,t,history)) if t else self.failure(404,"Ticket not found.",u)
        self.failure(404,"Page not found.",u)
    def do_POST(self):
        path=urlsplit(self.path).path
        try: length=int(self.headers.get("Content-Length","-1"))
        except ValueError: length=-1
        if length<0 or length>40000 or self.headers.get("Content-Type","").split(";")[0]!="application/x-www-form-urlencoded": return self.failure(400,"Invalid form request.")
        try:
            raw=parse_qs(self.rfile.read(length).decode("utf-8"),keep_blank_values=True,max_num_fields=30)
            f={k:v[0].strip() for k,v in raw.items()}
        except (ValueError,UnicodeError): return self.failure(400,"Invalid form data.")
        if path=="/login":
            # Same-origin browser form only; reject cross-site form submissions.
            if self.headers.get("Sec-Fetch-Site") == "cross-site": return self.failure(403,"Cross-site login denied.")
            name=f.get("username","").lower(); pw=raw.get("password",[""])[0]
            if len(name)>80 or len(pw)>512: return self.respond(400,login_page("Invalid credentials."))
            key=self.client_address[0]; ts=int(time.time())
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                attempts=c.execute("SELECT * FROM login_attempts WHERE key=?",(key,)).fetchone()
                if attempts and attempts["until"]>ts and attempts["count"]>=8: return self.respond(429,login_page("Too many attempts. Try again in 10 minutes."))
                found=c.execute("SELECT * FROM users WHERE username=?",(name,)).fetchone()
                check=digest(pw,found["salt"] if found else "0"*32)
                if not found or not hmac.compare_digest(check,found["pwhash"]):
                    n=attempts["count"]+1 if attempts and attempts["until"]>ts else 1
                    c.execute("INSERT OR REPLACE INTO login_attempts VALUES(?,?,?)",(key,n,ts+600))
                    return self.respond(401,login_page("Invalid username or password."))
                c.execute("DELETE FROM login_attempts WHERE key=?",(key,))
                c.execute("DELETE FROM sessions WHERE expires<=? OR token=?",(ts,token_hash(self.cookie())))
                tok=secrets.token_urlsafe(32)
                c.execute("INSERT INTO sessions VALUES(?,?,?,?)",(token_hash(tok),name,secrets.token_urlsafe(32),ts+28800))
            return self.redirect("/",self.cookie_header(tok,28800))
        u=self.user()
        if not u: return self.failure(401,"Sign in required.")
        if not hmac.compare_digest(f.get("csrf",""),u["csrf"]): return self.failure(403,"Invalid form token. Reload and try again.",u)
        if path=="/logout":
            with db() as c: c.execute("DELETE FROM sessions WHERE token=?",(token_hash(self.cookie()),))
            return self.redirect("/login",self.cookie_header("",0))
        if path=="/new":
            if u["role"]!="it_support": return self.failure(403,"Only IT Support can submit requests.",u)
            category=f.get("category","")
            if category not in TYPES or any((k in REQUIRED and not f.get(k)) or len(f.get(k,""))>n for k,_,n in FIELDS):
                return self.respond(400,new_page(u,f,"Complete all required fields and respect field length limits."))
            with db() as c:
                stamp=now()
                keys=["category"]+[x[0] for x in FIELDS]+["created_by","created_at","status"]
                vals=[category]+[f.get(x[0],"") for x in FIELDS]+[u["username"],stamp,"review"]
                i=c.execute("INSERT INTO tickets("+",".join(keys)+") VALUES("+",".join("?" for _ in keys)+")", vals).lastrowid
                c.execute("INSERT INTO audit(ticket_id,actor,role,action,note,created_at) VALUES(?,?,?,?,?,?)",(i,u["username"],u["role"],"Request submitted","Forwarded to InfoSec for review.",stamp))
            return self.redirect(f"/ticket/{i}")
        parts=path.strip("/").split("/")
        if len(parts)!=3 or parts[0]!="ticket" or not parts[1].isdigit() or len(parts[1])>=15 or parts[2] not in ("review","complete"): return self.failure(404,"Page not found.",u)
        i=int(parts[1]); review=parts[2]=="review"; required="infosec" if review else "infra_security"
        if u["role"]!=required: return self.failure(403,f"Only {ROLES[required]} can perform this action.",u)
        note=f.get("note",""); d=f.get("decision","")
        if not note or len(note)>2000 or (review and d not in ("approved","rejected")) or (not review and f.get("confirmed")!="yes"): return self.failure(400,"Valid remarks and required confirmation are mandatory.",u)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            t=c.execute("SELECT * FROM tickets WHERE id=?",(i,)).fetchone()
            if not t: return self.failure(404,"Ticket not found.",u)
            if t["status"]!=("review" if review else "implementation"): return self.failure(409,"This ticket has already moved to another stage.",u)
            stamp=now()
            if review:
                c.execute("UPDATE tickets SET status='implementation',decision=?,reviewer=?,review_note=?,reviewed_at=? WHERE id=?",(d,u["username"],note,stamp,i))
                act="Approved · Enable access" if d=="approved" else "Rejected · Disable / deny access"
            else:
                c.execute("UPDATE tickets SET status='completed',implementer=?,implementation_note=?,completed_at=? WHERE id=?",(u["username"],note,stamp,i))
                act="Completed · "+("Access enabled" if t["decision"]=="approved" else "Access disabled / denied")
            c.execute("INSERT INTO audit(ticket_id,actor,role,action,note,created_at) VALUES(?,?,?,?,?,?)",(i,u["username"],u["role"],act,note,stamp))
        self.redirect(f"/ticket/{i}")

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("setup")
    reset=sub.add_parser("reset-password"); reset.add_argument("role",choices=ROLES)
    serve=sub.add_parser("serve"); serve.add_argument("--host",default="127.0.0.1"); serve.add_argument("--port",type=int,default=8080); serve.add_argument("--cert"); serve.add_argument("--key")
    a=p.parse_args()
    if a.command=="setup": configure(); return
    if a.command=="reset-password": configure(a.role); return
    init()
    with db() as c:
        if c.execute("SELECT count(*) FROM users").fetchone()[0]!=3: p.error("Run setup first to configure all three roles.")
    if bool(a.cert)!=bool(a.key): p.error("Supply both --cert and --key for HTTPS.")
    srv=ThreadingHTTPServer((a.host,a.port),Handler); srv.secure=bool(a.cert)
    if srv.secure:
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.minimum_version=ssl.TLSVersion.TLSv1_2; context.load_cert_chain(a.cert,a.key); srv.socket=context.wrap_socket(srv.socket,server_side=True)
    print(f"Security Requests running at {'https' if srv.secure else 'http'}://{a.host}:{a.port}",flush=True)
    if not srv.secure: print("HTTP is for local testing only. Use HTTPS before allowing team access.",flush=True)
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
    finally: srv.server_close()
if __name__=="__main__": main()
