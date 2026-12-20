CampusCIT | Render deployment
=============================
This is a SEPARATE cloud version of the local Flask/PostgreSQL project.
Your working Windows version and its database are unaffected.

1. Extract this ZIP.
2. Create a PRIVATE repository on GitHub (github.com/new).
3. Upload the CONTENTS of CampusCIT_Render (not the ZIP or outer folder)
   so render.yaml, app.py and requirements.txt are at repository root.
   Commit the files. No npm, .venv, .env or db_config.ini files are needed.
4. Sign in at dashboard.render.com using GitHub, then New > Blueprint.
   Connect the private repository. Select main and render.yaml.
5. When asked for ADMIN_PASSWORD, create your own strong unique password
   (at least 12 characters; do not reuse the local demo password).
   Review both resources are on the Free plan, then Deploy Blueprint.
6. Wait for deployment. Open the web service's .onrender.com URL.
   Sign in with admin@campus.edu and the password you chose.
   The first start automatically creates the schema and sample records.
7. Under Campus directory > Users, edit other existing accounts to set
   unique passwords, or create new students/organizers/faculty. Sign out
   and sign in with that account to test different access levels.
   Never share the administrator password with students.
8. Department registry provides the simple native HTML/Jinja form. The
   original project functionality otherwise remains the same.

The cloud database is separate from the local PostgreSQL installation.
It starts with fresh sample records, not your local data. Its internal
connection string is supplied by the Blueprint; do not paste it into GitHub.
Changing ADMIN_PASSWORD in Render and redeploying rotates the initial
administrator password and ends its existing sessions.
The seeded non-admin accounts have random unknown passwords until you
set their individual passwords in the Users page.
The website is a student demonstration, not a production-hardened service.
Use fictional records only. Free Render databases expire after 30 days;
free web services can also sleep when idle. Review any pricing prompts
before committing. Keep a backup of your local project and database.
