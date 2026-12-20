"""CampusCIT Flask application. All records are stored in PostgreSQL."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from contextlib import closing
import hashlib
import hmac
import re
import secrets

from flask import Flask, request, jsonify, render_template, redirect, url_for
from flask.json.provider import DefaultJSONProvider
import psycopg2
from psycopg2 import errors

from db import connect, hash_password, verify_password

class PortalJSON(DefaultJSONProvider):
    @staticmethod
    def default(value):
        if isinstance(value, datetime):
            return value.astimezone(timezone.utc).isoformat().replace("+00:00","Z")
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, time):
            return value.strftime("%H:%M")
        return DefaultJSONProvider.default(value)

app = Flask(__name__)
app.json = PortalJSON(app)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024

ROLES = ("ADMIN","ORGANIZER","FACULTY","STUDENT")
TYPES = ("Technical","Cultural","Sports","Workshop","Seminar","Academic","Other")
STATUSES = ("OPEN","CLOSED","DRAFT","COMPLETED","CANCELLED")

class PortalError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status

def fail(message, status=400):
    raise PortalError(message, status)

def text_field(v, label):
    if not isinstance(v,str) or not v.strip() or len(v)>200:
        fail(f"{label} is required (maximum 200 characters).")
    return v.strip()

def integer(v, label="Select a valid record.", max_value=2147483647):
    if isinstance(v,bool) or not re.fullmatch(r"[0-9]+",str(v or "")):
        fail(label)
    n = int(v)
    if not 1 <= n <= max_value:
        fail(label)
    return n

def positive(v,label):
    return integer(v, f"{label} must be a positive whole number.",100000)

def parse_date(v):
    if not isinstance(v,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",v):
        fail("Enter a valid date.")
    try:
        return date.fromisoformat(v)
    except ValueError:
        fail("Enter a valid date.")

def parse_time(v):
    if not isinstance(v,str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d",v):
        fail("Enter a valid time.")
    return time.fromisoformat(v)

def today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()

def token():
    v = request.cookies.get("campus_session","")
    return v if re.fullmatch(r"[0-9a-f]{64}",v) else ""

def digest(v):
    return hashlib.sha256(v.encode()).hexdigest()

def db_error(exc):
    if isinstance(exc, PortalError):
        return str(exc), exc.status
    if isinstance(exc, errors.UniqueViolation):
        return "This record already exists.",409
    if isinstance(exc, errors.ForeignKeyViolation):
        return "This record is linked to other records and cannot be removed (or the selected record is missing).",409
    if isinstance(exc, errors.CheckViolation):
        return "This change violates a database constraint.",400
    if isinstance(exc, psycopg2.OperationalError):
        return "PostgreSQL is unavailable. Check the server and run setup_db.py.",503
    app.logger.exception("Portal operation failed")
    return "The operation could not be completed. Please try again.",500

class PortalDB:
    """Database operations use parameterized SQL, inside one transaction."""
    def __init__(self, cur):
        self.cur = cur

    def all(self, query, *args):
        self.cur.execute(query,args)
        return self.cur.fetchall()

    def one(self, query, *args):
        self.cur.execute(query,args)
        return self.cur.fetchone()

    def run(self, query, *args):
        self.cur.execute(query,args)
        return self.cur.rowcount

    def current(self):
        if not token():
            return None
        return self.one('''SELECT u.user_id,u.full_name,u.email,u.role,u.phone,u.dept_id,d.dept_name
            FROM login_session s JOIN "user" u ON u.user_id=s.user_id
            JOIN department d ON d.dept_id=u.dept_id
            WHERE token_hash=%s AND expires_at>now()''',digest(token()))

    def manage(self,u,eid):
        if u["role"]=="ADMIN":
            return
        if u["role"] in ("ORGANIZER","FACULTY") and self.one(
            """SELECT event_id FROM event e WHERE event_id=%s AND
            (created_by=%s OR EXISTS(SELECT 1 FROM event_assignment a WHERE a.event_id=e.event_id AND a.user_id=%s))""",
            eid,u["user_id"],u["user_id"]):
            return
        fail("You do not have access to manage this event.",403)

    def admin(self,u):
        if u["role"]!="ADMIN":
            fail("Administrator access is required.",403)

    def organizer(self,u):
        if u["role"] not in ("ADMIN","ORGANIZER"):
            fail("Organizer access required.",403)

    def snapshot(self,u):
        staff = u["role"] != "STUDENT"
        admin = u["role"] == "ADMIN"
        uid = u["user_id"]
        public_events = "" if staff else " WHERE e.status NOT IN ('DRAFT','CANCELLED') "
        reg_scope, args = ("",[]) if admin else (
            (" WHERE e.created_by=%s OR EXISTS(SELECT 1 FROM event_assignment x WHERE x.event_id=e.event_id AND x.user_id=%s)",[uid,uid])
            if staff else (" WHERE r.user_id=%s",[uid]))
        return dict(account=u,
            departments=self.all('SELECT d.*,(SELECT COUNT(*) FROM "user" u WHERE u.dept_id=d.dept_id) user_count FROM department d ORDER BY dept_name'),
            users=self.all('SELECT u.user_id,u.full_name,u.email,u.role,u.phone,u.dept_id,d.dept_name FROM "user" u JOIN department d ON u.dept_id=d.dept_id ORDER BY u.full_name') if staff else [u],
            events=self.all('''SELECT e.*,u.full_name creator,
                (SELECT COUNT(*) FROM registration r WHERE r.event_id=e.event_id AND r.registration_status='CONFIRMED') registered
                FROM event e JOIN "user" u ON u.user_id=e.created_by''' + public_events + " ORDER BY e.event_id DESC"),
            schedules=self.all("""SELECT s.*,e.event_name,e.event_type,e.status,v.venue_name,v.location,v.capacity
                FROM event_schedule s JOIN event e ON e.event_id=s.event_id JOIN venue v ON v.venue_id=s.venue_id"""
                + public_events + " ORDER BY s.event_date,s.start_time"),
            venues=self.all("SELECT * FROM venue ORDER BY venue_name"),
            registrations=self.all('''SELECT r.*,u.full_name,u.email,u.dept_id,d.dept_name,e.event_name,e.event_type,a.checkin_time,a.attendance_status
                FROM registration r JOIN "user" u ON u.user_id=r.user_id JOIN department d ON d.dept_id=u.dept_id
                JOIN event e ON r.event_id=e.event_id LEFT JOIN attendance a ON r.registration_id=a.registration_id'''
                + reg_scope + " ORDER BY r.registration_id DESC",*args),
            assignments=self.all('''SELECT a.*,u.full_name,u.email,e.event_name FROM event_assignment a
                JOIN "user" u ON u.user_id=a.user_id JOIN event e ON e.event_id=a.event_id
                ORDER BY a.event_id,a.assignment_role''') if staff else [])

    def mutate(self,u,p):
        action=p.get("action")
        # Serialize portal writes so capacity and schedule collision checks are atomic.
        self.run("SELECT pg_advisory_xact_lock(542011)")
        if action=="saveEvent":
            self.organizer(u)
            name=text_field(p.get("event_name"),"Event name")
            description=str(p.get("description") or "").strip()[:5000]
            kind=p.get("event_type")
            deadline=parse_date(p.get("registration_deadline"))
            cap=positive(p.get("max_participants"),"Participant limit")
            status=p.get("status")
            if kind not in TYPES or status not in STATUSES:
                fail("Enter a valid event type, deadline and status.")
            if p.get("event_id"):
                eid=integer(p["event_id"])
                self.manage(u,eid)
                if self.one("SELECT COUNT(*) n FROM registration WHERE event_id=%s AND registration_status='CONFIRMED'",eid)["n"]>cap:
                    fail("Capacity cannot be lower than confirmed registrations.")
                if status!="CANCELLED" and self.one("""SELECT a.event_id FROM event_schedule a JOIN event_schedule b ON
                    a.event_date=b.event_date AND a.venue_id=b.venue_id AND a.start_time<b.end_time AND a.end_time>b.start_time
                    JOIN event x ON b.event_id=x.event_id WHERE a.event_id=%s AND b.event_id!=a.event_id AND x.status!='CANCELLED'""",eid):
                    fail("Existing sessions conflict with another event. Reschedule before reopening.")
                if self.one("""SELECT s.event_id FROM event_schedule s JOIN venue v ON s.venue_id=v.venue_id
                    WHERE s.event_id=%s AND (v.capacity<%s OR s.event_date<%s)""",eid,cap,deadline):
                    fail("Capacity or deadline conflicts with an existing session.")
                if not self.run("UPDATE event SET event_name=%s,description=%s,event_type=%s,registration_deadline=%s,max_participants=%s,status=%s WHERE event_id=%s",
                                name,description,kind,deadline,cap,status,eid):
                    fail("Event not found.",404)
            else:
                self.run("INSERT INTO event(event_name,description,event_type,registration_deadline,max_participants,status,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s)",
                         name,description,kind,deadline,cap,status,u["user_id"])
        elif action=="deleteEvent":
            eid=integer(p.get("event_id"))
            self.manage(u,eid); self.organizer(u)
            if self.one("SELECT registration_id FROM registration WHERE event_id=%s",eid):
                fail("Events with registration history cannot be deleted. Cancel them instead.")
            self.run("DELETE FROM event_assignment WHERE event_id=%s",eid)
            self.run("DELETE FROM event WHERE event_id=%s",eid)
        elif action=="saveSchedule":
            eid,vid=integer(p.get("event_id")),integer(p.get("venue_id"))
            self.manage(u,eid)
            d,start,end=parse_date(p.get("event_date")),parse_time(p.get("start_time")),parse_time(p.get("end_time"))
            if start>=end:
                fail("Enter an end time later than the start.")
            e=self.one("SELECT * FROM event WHERE event_id=%s",eid)
            v=self.one("SELECT * FROM venue WHERE venue_id=%s",vid)
            if not e or not v:
                fail("Event or venue not found.")
            if v["capacity"]<e["max_participants"]:
                fail("Venue capacity is lower than the event participant limit.")
            if d<e["registration_deadline"]:
                fail("Session cannot precede the registration deadline.")
            no=integer(p["schedule_no"]) if p.get("schedule_no") else 0
            if self.one("""SELECT s.event_id FROM event_schedule s JOIN event e ON s.event_id=e.event_id
                WHERE e.status!='CANCELLED' AND s.event_date=%s AND s.start_time<%s AND s.end_time>%s
                AND (s.venue_id=%s OR s.event_id=%s) AND NOT(s.event_id=%s AND s.schedule_no=%s)""",
                d,end,start,vid,eid,eid,no):
                fail("Schedule conflict: the venue or this event already has an overlapping session.",409)
            if no:
                self.run("UPDATE event_schedule SET venue_id=%s,event_date=%s,start_time=%s,end_time=%s WHERE event_id=%s AND schedule_no=%s",vid,d,start,end,eid,no)
            else:
                self.run("""INSERT INTO event_schedule(event_id,schedule_no,venue_id,event_date,start_time,end_time)
                    VALUES(%s,COALESCE((SELECT MAX(schedule_no)+1 FROM event_schedule WHERE event_id=%s),1),%s,%s,%s,%s)""",eid,eid,vid,d,start,end)
        elif action=="deleteSchedule":
            eid=integer(p.get("event_id")); self.manage(u,eid)
            self.run("DELETE FROM event_schedule WHERE event_id=%s AND schedule_no=%s",eid,integer(p.get("schedule_no")))
        elif action=="register":
            eid=integer(p.get("event_id"))
            uid=u["user_id"] if u["role"]=="STUDENT" else integer(p.get("user_id"))
            if u["role"]!="STUDENT":
                self.manage(u,eid)
            if not self.one("""SELECT user_id FROM "user" WHERE user_id=%s AND role='STUDENT'""",uid):
                fail("Select a student.")
            prev=self.one("SELECT * FROM registration WHERE user_id=%s AND event_id=%s",uid,eid)
            if prev and prev["registration_status"]=="CONFIRMED":
                fail("This student is already registered.",409)
            if not self.run("""INSERT INTO registration(user_id,event_id,registration_date,registration_status)
                SELECT %s,e.event_id,now(),'CONFIRMED' FROM event e WHERE e.event_id=%s AND e.status='OPEN' AND e.registration_deadline>=%s
                AND (SELECT COUNT(*) FROM registration r WHERE r.event_id=e.event_id AND r.registration_status='CONFIRMED')<e.max_participants
                ON CONFLICT(user_id,event_id) DO UPDATE SET registration_date=EXCLUDED.registration_date,registration_status='CONFIRMED'
                WHERE registration.registration_status='CANCELLED'""",uid,eid,today()):
                fail("Registration is closed, the deadline has passed, or the event is full.",409)
        elif action=="cancelRegistration":
            rid=integer(p.get("registration_id"))
            r=self.one("SELECT * FROM registration WHERE registration_id=%s",rid)
            if not r:
                fail("Registration not found.",404)
            if u["role"]=="STUDENT":
                if r["user_id"]!=u["user_id"]:
                    fail("Access denied.",403)
            else:
                self.manage(u,r["event_id"])
            if self.one("SELECT registration_id FROM attendance WHERE registration_id=%s AND attendance_status='PRESENT'",rid):
                fail("A checked-in registration cannot be cancelled.")
            self.run("DELETE FROM attendance WHERE registration_id=%s",rid)
            self.run("UPDATE registration SET registration_status='CANCELLED' WHERE registration_id=%s",rid)
        elif action=="attendance":
            rid=integer(p.get("registration_id"))
            r=self.one("SELECT * FROM registration WHERE registration_id=%s",rid)
            if not r or r["registration_status"]!="CONFIRMED":
                fail("Only confirmed registrations can have attendance.")
            self.manage(u,r["event_id"])
            status=p.get("attendance_status")
            if status=="UNMARKED":
                self.run("DELETE FROM attendance WHERE registration_id=%s",rid)
            elif status in ("PRESENT","ABSENT"):
                self.run("""INSERT INTO attendance(registration_id,checkin_time,attendance_status) VALUES(%s,%s,%s)
                    ON CONFLICT(registration_id) DO UPDATE SET checkin_time=EXCLUDED.checkin_time,attendance_status=EXCLUDED.attendance_status""",
                    rid,datetime.now(timezone.utc) if status=="PRESENT" else None,status)
            else:
                fail("Invalid attendance status.")
        elif action=="saveVenue":
            self.admin(u)
            name=text_field(p.get("venue_name"),"Venue name")
            location=text_field(p.get("location"),"Location")
            cap=positive(p.get("capacity"),"Capacity")
            if p.get("venue_id"):
                vid=integer(p["venue_id"])
                if self.one("SELECT s.event_id FROM event_schedule s JOIN event e ON s.event_id=e.event_id WHERE s.venue_id=%s AND e.max_participants>%s",vid,cap):
                    fail("Capacity is too small for an event scheduled at this venue.")
                self.run("UPDATE venue SET venue_name=%s,location=%s,capacity=%s WHERE venue_id=%s",name,location,cap,vid)
            else:
                self.run("INSERT INTO venue(venue_name,location,capacity) VALUES(%s,%s,%s)",name,location,cap)
        elif action=="deleteVenue":
            self.admin(u)
            self.run("DELETE FROM venue WHERE venue_id=%s",integer(p.get("venue_id")))
        elif action=="saveDepartment":
            self.admin(u)
            name=text_field(p.get("dept_name"),"Department name")
            if p.get("dept_id"):
                self.run("UPDATE department SET dept_name=%s WHERE dept_id=%s",name,integer(p["dept_id"]))
            else:
                self.run("INSERT INTO department(dept_name) VALUES(%s)",name)
        elif action=="deleteDepartment":
            self.admin(u)
            self.run("DELETE FROM department WHERE dept_id=%s",integer(p.get("dept_id")))
        elif action=="saveUser":
            self.admin(u)
            name=text_field(p.get("full_name"),"Full name")
            email=text_field(p.get("email"),"Email").lower()
            phone=str(p.get("phone") or "").strip()
            role,dept=p.get("role"),integer(p.get("dept_id"))
            password=str(p.get("password") or "")
            if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email) or role not in ROLES or (phone and not re.fullmatch(r"[+\d\s()-]{7,20}",phone)):
                fail("Enter a valid email, phone number and role.")
            if p.get("user_id"):
                uid=integer(p["user_id"])
                existing=self.one('SELECT email,role FROM "user" WHERE user_id=%s',uid)
                if not existing:
                    fail("User not found.",404)
                if uid==1 and (role!=existing["role"] or email!=existing["email"] or password):
                    fail("The initial administrator account is managed through the hosting configuration.")
                if password == "Campus@123":
                    fail("Please choose a different password.")
                if password and len(password)<12:
                    fail("Password must have at least 12 characters.")
                if password:
                    self.run('UPDATE "user" SET full_name=%s,email=%s,phone=%s,role=%s,dept_id=%s,password_hash=%s WHERE user_id=%s',
                        name,email,phone,role,dept,hash_password(password),uid)
                else:
                    self.run('UPDATE "user" SET full_name=%s,email=%s,phone=%s,role=%s,dept_id=%s WHERE user_id=%s',name,email,phone,role,dept,uid)
            else:
                if password=="Campus@123":
                    fail("Please choose a different password.")
                if len(password)<12:
                    fail("Password must have at least 12 characters.")
                self.run('INSERT INTO "user"(full_name,email,phone,role,dept_id,password_hash) VALUES(%s,%s,%s,%s,%s,%s)',
                         name,email,phone,role,dept,hash_password(password))
        elif action=="deleteUser":
            self.admin(u); uid=integer(p.get("user_id"))
            if uid==1 or uid==u["user_id"]:
                fail("The initial administrator or your own account cannot be deleted.")
            self.run('DELETE FROM "user" WHERE user_id=%s',uid)
        elif action=="assign":
            eid,uid,role=integer(p.get("event_id")),integer(p.get("user_id")),p.get("assignment_role")
            self.manage(u,eid); self.organizer(u)
            account=self.one('SELECT role FROM "user" WHERE user_id=%s',uid)
            if not account or (role,account["role"]) not in (("FACULTY_COORDINATOR","FACULTY"),("ORGANIZER","ORGANIZER")):
                fail("The account must match the assignment role.")
            self.run("INSERT INTO event_assignment(user_id,event_id,assignment_role) VALUES(%s,%s,%s)",uid,eid,role)
        elif action=="removeAssignment":
            a=self.one("SELECT * FROM event_assignment WHERE assignment_id=%s",integer(p.get("assignment_id")))
            if not a:
                fail("Assignment not found.",404)
            self.manage(u,a["event_id"]); self.organizer(u)
            self.run("DELETE FROM event_assignment WHERE assignment_id=%s",a["assignment_id"])
        else:
            fail("Unknown operation.")

@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    if request.path.startswith("/api/") or request.path=="/database-demo":
        response.headers["Cache-Control"]="no-store"
    return response

@app.get("/")
def index():
    return render_template("index.html")

@app.route("/api/portal",methods=["GET","POST"])
def portal():
    try:
        with closing(connect()) as conn, conn, conn.cursor() as cur:
            db=PortalDB(cur)
            if request.method=="GET":
                u=db.current()
                return jsonify(db.snapshot(u) if u else {"account":None})
            p=request.get_json(silent=True)
            if not isinstance(p,dict):
                fail("Send a JSON request.")
            if p.get("action") == "demo":
                fail("Please sign in with your own account.",403)
            if p.get("action") == "login":
                email=str(p.get("email") or "").strip().lower()
                password=str(p.get("password") or "")
                if password == "Campus@123":
                    fail("Invalid email or password.",401)
                u=db.one('SELECT user_id,password_hash FROM "user" WHERE email=%s',email)
                if not u or not verify_password(password,u["password_hash"]):
                    fail("Invalid email or password.",401)
                raw=secrets.token_hex(32)
                db.run("DELETE FROM login_session WHERE expires_at<=now() OR token_hash=%s",digest(token()))
                db.run("INSERT INTO login_session VALUES(%s,%s,now()+interval '7 days')",digest(raw),u["user_id"])
                response=jsonify(ok=True)
                response.set_cookie("campus_session",raw,httponly=True,samesite="Lax",max_age=604800,secure=True)
                return response
            if p.get("action")=="logout":
                if token():
                    db.run("DELETE FROM login_session WHERE token_hash=%s",digest(token()))
                response=jsonify(ok=True)
                response.delete_cookie("campus_session",secure=True,httponly=True,samesite="Lax")
                return response
            u=db.current()
            if not u:
                fail("Please sign in.",401)
            db.mutate(u,p)
            return jsonify(db.snapshot(u))
    except (PortalError, psycopg2.Error) as exc:
        msg,status=db_error(exc)
        return jsonify(error=msg),status

@app.route("/database-demo", methods=["GET","POST"])
def database_demo():
    """Simple HTML POST -> Flask -> PostgreSQL -> SELECT -> Jinja table."""
    try:
        with closing(connect()) as conn, conn, conn.cursor() as cur:
            db=PortalDB(cur)
            u=db.current()
            if not u or u["role"]!="ADMIN":
                return redirect(url_for("index"))
            csrf=digest(token()+":database-demo")
            if request.method=="POST":
                if not hmac.compare_digest(request.form.get("csrf",""),csrf):
                    fail("Form expired. Reload and try again.",403)
                name=text_field(request.form.get("dept_name"),"Department name")
                db.run("SELECT pg_advisory_xact_lock(542011)")
                db.run("INSERT INTO department(dept_name) VALUES(%s)",name)
                return redirect(url_for("database_demo",saved=1))
            rows=db.all("SELECT dept_id,dept_name FROM department ORDER BY dept_id")
            return render_template("database_demo.html",departments=rows,csrf=csrf,saved=request.args.get("saved"))
    except (PortalError, psycopg2.Error) as exc:
        msg,status=db_error(exc)
        return render_template("database_demo.html",error=msg,departments=[],csrf="",saved=False),status

if __name__=="__main__":
    print("CampusCIT: open http://127.0.0.1:5000")
    app.run(host="127.0.0.1",port=5000,debug=False)
