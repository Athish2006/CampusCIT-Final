"""PostgreSQL connection helpers and sample data."""
from pathlib import Path
from datetime import date, timedelta, datetime, timezone
import os
import hashlib
import hmac
import secrets
import psycopg2
from psycopg2.extras import RealDictCursor

ROOT = Path(__file__).resolve().parent
def connect(**overrides):
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError("DATABASE_URL is required; use the Render Blueprint configuration.")
    return psycopg2.connect(dsn, **overrides, connect_timeout=10,
                            cursor_factory=RealDictCursor)

def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ":" + hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100000).hex()

def verify_password(password, hashed):
    return hmac.compare_digest(hash_password(password, hashed.split(":")[0]), hashed)

def seed(cur):
    """Populate only a fresh database; never overwrite existing records."""
    cur.execute("SELECT pg_advisory_xact_lock(542011)")
    cur.execute("SELECT dept_id FROM department LIMIT 1")
    if cur.fetchone():
        return
    departments = ["Information Science & Engineering", "Computer Science & Engineering",
                   "Electronics & Communication", "Mechanical Engineering", "Administration"]
    cur.executemany("INSERT INTO department(dept_id,dept_name) VALUES(%s,%s)", enumerate(departments, 1))
    users = [
        ("Admin","admin@campus.edu","ADMIN",5), ("Rohan Mehta","organizer@campus.edu","ORGANIZER",1),
        ("Dr. Priya Rao","faculty@campus.edu","FACULTY",1), ("Aarav Kumar","student@campus.edu","STUDENT",1),
        ("Ananya Sharma","ananya@campus.edu","STUDENT",2), ("Vikram Nair","vikram@campus.edu","STUDENT",3),
        ("Diya Patel","diya@campus.edu","STUDENT",1), ("Kiran Reddy","kiran@campus.edu","STUDENT",2),
        ("Nisha Rao","nisha@campus.edu","STUDENT",4), ("Arjun Das","arjun@campus.edu","STUDENT",1),
        ("Meera Iyer","meera@campus.edu","STUDENT",2), ("Dev Shah","dev@campus.edu","STUDENT",3)
    ]
    cur.executemany('INSERT INTO "user"(user_id,full_name,email,role,dept_id,password_hash) VALUES(%s,%s,%s,%s,%s,%s)',
                    [(i,*u,hash_password(secrets.token_urlsafe(32))) for i,u in enumerate(users,1)])
    venues = [("Main Auditorium","Academic Block A",300),("Computer Lab 201","ISE Block, 2nd Floor",60),
              ("Seminar Hall","Academic Block B",120),("Sports Ground","Outdoor Campus",250),
              ("Innovation Lab","CSE Block, 1st Floor",40)]
    cur.executemany("INSERT INTO venue(venue_id,venue_name,location,capacity) VALUES(%s,%s,%s,%s)",
                    [(i,*v) for i,v in enumerate(venues,1)])
    events = [
        ("Tech Innovate 2026","Technical","Interdepartmental technology meetup featuring student projects, discussions and demonstrations.",120,6,"OPEN",1),
        ("Python for Data Science","Workshop","Hands-on workshop covering data analysis and Python libraries. Bring your laptop.",60,9,"OPEN",2),
        ("Campus Cultural Fest","Cultural","A day of music, art and cultural competitions by student clubs.",200,13,"OPEN",1),
        ("Interdepartmental Volleyball","Sports","Friendly volleyball tournament for college departments.",80,16,"OPEN",4),
        ("Career Readiness Seminar","Seminar","A faculty-led session on internships, networking and interview preparation.",100,20,"DRAFT",3),
        ("Database Design Workshop","Workshop","Practical session on relational schemas and SQL queries.",40,-3,"COMPLETED",5)
    ]
    td = date.today()
    for i,(name,kind,description,cap,days,status,venue) in enumerate(events,1):
        cur.execute("INSERT INTO event(event_id,event_name,event_type,description,max_participants,registration_deadline,status,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,2)",
                    (i,name,kind,description,cap,td+timedelta(days=days-1),status))
        cur.execute("INSERT INTO event_schedule VALUES(%s,1,%s,%s,%s,%s)",
                    (i,venue,td+timedelta(days=days),"14:00" if i==3 else "10:00","17:00" if i==3 else "12:00"))
        cur.execute("INSERT INTO event_assignment(user_id,event_id,assignment_role) VALUES(2,%s,'ORGANIZER'),(3,%s,'FACULTY_COORDINATOR')",(i,i))
    for eid, ids in [(1,[4,5,6,7,8,9,10,11,12]),(2,[4,5,7,8,11]),(3,[5,6,8,9,10,11,12]),(4,[6,8,10,12]),(6,[4,5,6,7,8,9,10])]:
        for uid in ids:
            cur.execute("INSERT INTO registration(user_id,event_id,registration_date) VALUES(%s,%s,%s) RETURNING registration_id",
                        (uid,eid,datetime.now(timezone.utc)-timedelta(days=5)))
            rid = cur.fetchone()["registration_id"]
            if eid==6:
                cur.execute("INSERT INTO attendance VALUES(%s,%s,%s)", (rid,None if uid==9 else datetime.now(timezone.utc)-timedelta(days=3),"ABSENT" if uid==9 else "PRESENT"))
    for table, col in [('department','dept_id'),('user','user_id'),('venue','venue_id'),('event','event_id')]:
        # The identifiers are fixed, not user input.
        cur.execute(f'SELECT setval(pg_get_serial_sequence(%s,%s), (SELECT MAX("{col}") FROM "{table}"))',
                    (f'"{table}"',col))
