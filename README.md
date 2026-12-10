# Taskflow

**English** · [Français](README.fr.md)

A self-hosted, multi-account task manager. Everyone gets their own account,
their own tasks, their own categories and their own estimation history.
Nobody sees anybody else's tasks.

What it does that a plain to-do list doesn't:

- it **learns how long your tasks really take** and pre-fills the duration
  next time;
- it **sends email reminders** before the deadline, to the account's login
  address;
- it **tells you when your week doesn't add up**, and suggests what to move.

<p align="center">
  <img src="docs/screenshots/preview.gif" alt="Taskflow preview: dashboard, task form, planning, calendar" width="900">
</p>

| Dashboard | Task form |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Task form](docs/screenshots/task.png) |
| **Planning** | **Calendar** |
| ![Planning](docs/screenshots/planning.png) | ![Calendar](docs/screenshots/calendar.png) |

<details>
<summary>Light theme</summary>

![Dashboard, light theme](docs/screenshots/dashboard-light.png)

</details>

> Screenshots taken on a demo instance with made-up data. The interface is
> available in English and French (switch at the top of every page).

---

## Feature tour

Six tabs, no more.

| Tab | What it's for |
|---|---|
| **Dashboard** | What's overdue, what's due today, the load for the next 7 days, your estimation bias |
| **Tasks** | The full list, filterable by state and by day, 50 rows per page |
| **Calendar** | The month, with a load bar for each day |
| **Activities** | Things that take time without being work: sport, appointments, classes |
| **Planning** | Days that overflow, and concrete moves to approve |
| **Settings** | Reminders, morning summary, capacity, working days, days off, categories, calendar feed, password |

A search bar sits at the top of every page, and a running timer stays visible
from one page to the next.

### What a task can hold

| Item | Detail |
|---|---|
| Category and custom fields | Each category can ask for its own information (type, quantity, note) |
| Deadline | Date **and** time |
| Estimated duration | One-click presets or any value you type, pre-filled from history |
| Actual duration | Timed, or entered by hand |
| Priority | High, normal, low -- used when replanning |
| Steps | A checklist, can be pasted in one go |
| Attachments | JPG, PNG, WEBP, GIF, HEIC, PDF, 10 MB per file |
| Reminders | The account's settings, or settings specific to this task |
| Recurrence | Recreates itself once done |

### What it doesn't do

No task sharing between accounts, no notification other than email. In-app
administration is limited to the ADMIN_EMAIL account: release announcements
and the update button (Settings > About).

---

## System requirements

Taskflow is light: one Python process and a SQLite file, no separate
database server. Enough to try it out on a small LXC container.

| | Minimum | Recommended |
|---|---|---|
| **CPU** | 1 vCPU | 1 vCPU |
| **RAM** | 512 MB | 1 GB |
| **Disk** | 4 GB | 4 GB + 200 MB per account that attaches files |
| **System** | Debian 12 or 13, Python 3.11 or later | Debian 13 in an LXC container (Proxmox) |

What these numbers are based on:

- **RAM**: the running service uses about 100 MB. The extra room is for the
  install and updates, which download and build the Python environment.
- **Disk**: the application and its Python environment take about 70 MB,
  and the database stays small (a few hundred KB for an active account).
  What grows is **attachments**: up to 200 MB per account by default
  (`USER_QUOTA_MB` in `.env`). Count also the copies of the database kept
  at each update (the last 2) and your own backups if they stay in the
  container.
- **Python**: the libraries need 3.10 or later; the test suite is run on
  3.11 (Debian 12) and 3.13 (Debian 13). The Proxmox script installs its own
  Python 3.13.

Network:

| Direction | What for |
|---|---|
| Inbound, port **8000** | The web interface (or 80/443 behind a reverse proxy, see [HTTPS](#9-https)) |
| Outbound, HTTPS | Install and updates: Debian packages, Python packages (PyPI), GitHub releases |
| Outbound, SMTP (587 or 465) | Reminders and account emails, if a mail server is set up |

Any recent browser works, on computer or phone.

---

## One-command install on Proxmox

In the Proxmox host shell (node > Shell):

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/THE-MRU-71/taskflow/main/ct/taskflow.sh)"
```

The script creates a Debian 13 LXC container, installs Taskflow in it and
shows the address to open (`http://IP:8000`). It uses the
[Proxmox VE Helper-Scripts](https://community-scripts.org) engine: same
menus, same advanced options (ID, RAM, network...).

Then:

1. Open the address straight away: on a fresh instance, the first account
   can sign up freely.
2. On first launch, a page asks for the outgoing mail server (SMTP), the
   sender and the administrator's address, with a button to send a test
   email. You can skip this step. Then create your account with the
   administrator's address: it becomes the admin account. Other settings live
   in `/opt/taskflow/.env` (documented in `.env.example`).
3. To update later, type `update` in the container console: the latest
   GitHub release is installed, the database and the `.env` are kept.

The service runs as root inside the container (the container is the
isolation), with the same systemd lockdown as the manual install: it can only
write to `/opt/taskflow/data` and the deletion log. The in-app "Update"
button is not installed by this script; it is available with the manual
install below.

---

## Manual install (archive)

Copy the archive into the container, extract it, run the script:

```bash
tar xzf taskflow-vX.Y.Z.tar.gz
cd taskflow
bash install.sh
```

`tar xzf`: `x` extracts, `z` decompresses gzip, `f` names the file.

The script does everything: system packages, time zone, service account,
Python environment, session key generation, systemd unit, startup and health
check. It prints the address to open at the end.

Safe to re-run: it doesn't touch an existing `.env` or the existing database.
So it is also the update command.

The numbered sections below describe the same steps by hand, for those who
want to understand or adapt them.

---

## 1. Prepare the LXC container

From the **Proxmox node shell**:

Find the exact name of the Debian 13 template, and download it if needed:

```bash
pveam update
pveam available --section system | grep debian-13
pveam download local debian-13-standard_13.X-Y_amd64.tar.zst   # name shown by the previous command
```

`pveam update` refreshes the list of templates, `pveam available` shows
them, `pveam download local ...` stores the chosen one in the `local`
storage. Then create the container with that same name:

```bash
pct create 121 local:vztmpl/debian-13-standard_13.X-Y_amd64.tar.zst \
  --hostname taskflow \
  --cores 1 --memory 1024 --swap 512 \
  --rootfs local-lvm:4 \
  --net0 name=eth0,bridge=vmbr0,ip=dhcp \
  --unprivileged 1 --features nesting=1 \
  --onboot 1
pct start 121
pct enter 121
```

| Option | What it does |
|---|---|
| `121` | Container ID, change it if already taken |
| `--memory 1024` | 1 GB: the service uses about 100 MB, the rest is room for installs and updates (512 MB works) |
| `--rootfs local-lvm:4` | 4 GB disk; add 200 MB per account that attaches files, see [System requirements](#system-requirements) |
| `--unprivileged 1` | Unprivileged container: safer, the app needs nothing more |
| `--onboot 1` | The container restarts with the host |
| `pct enter 121` | Opens a root shell in the container |

---

## 2. Install system dependencies

```bash
apt update && apt upgrade -y
apt install -y python3 python3-venv python3-pip sqlite3
timedatectl set-timezone Europe/London   # your time zone
```

`timedatectl` matters: deadlines are stored in the server's local time. If
the container stays on UTC, reminders go out shifted by your time zone
offset.

---

## 3. Deploy the application

```bash
adduser --system --group --home /opt/taskflow taskflow
```

Creates a service user with no password and no login shell: if the app is
compromised, the attacker only gets this account's rights.

```bash
cd /opt/taskflow
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
mkdir -p data/uploads
chown -R taskflow:taskflow /opt/taskflow
```

| Command | What it does |
|---|---|
| `python3 -m venv .venv` | Isolated Python environment, so Debian's Python stays clean |
| `pip install -r requirements.txt` | Installs the libraries **into that environment** |
| `mkdir -p data/uploads` | Creates the folder for the database and attachments: it's the only place the service is allowed to write |
| `chown -R` | Gives the folder to the service account, otherwise it can't write the database |

---

## 4. Configure

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_hex(32))"
nano .env
```

In `.env`, put the database and attachments in `data/`, the only folder the
service may write to (the systemd unit locks the rest):

```
DATABASE_URL=sqlite:///./data/taskflow.db
UPLOAD_DIR=./data/uploads
```

The second command generates a random key: paste it into `SECRET_KEY`.
This key signs session cookies -- if it is weak or public, anyone can forge
a valid session.

Set `BASE_URL` to the **public** address of the service. It is used twice:
in the links inside reminder emails, and in the calendar feed address shown
in the settings. A wrong value gives a feed that calendars can never reach.

The install script only replaces `BASE_URL` with the local IP if the file
still holds the example address (`mondomaine.tld`). A public address you
already set is kept.

`SECURE_COOKIES` is `false` in the template, so a first login over http
(local IP) works. As soon as the service answers over https, set it to
`true`. Not the other way round: set to `true` on an http address, the
browser refuses the cookie and logging in becomes impossible.

---

## 5. Run as a service

```bash
cp /opt/taskflow/taskflow.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now taskflow
systemctl status taskflow
```

| Command | What it does |
|---|---|
| `daemon-reload` | Re-reads unit files, required after any change |
| `enable --now` | `enable` = start at boot, `--now` = also start right away |
| `status` | Should show `active (running)` |

Follow the logs live:

```bash
journalctl -u taskflow -f
```

`-u` filters on the unit, `-f` follows the stream like `tail -f`.

---

## 6. Opening accounts

Sign-up is controlled by `REGISTRATION_MODE` in `.env`:

| Value | What happens |
|---|---|
| `candidature` (default) | The login page offers "Request access". The person fills in a short form (first name, occupation, what they want to organise, current tool, how they heard of Taskflow), confirms their address, then the administrator accepts or declines in **Settings > About > Access requests**. Once accepted, they get an invitation valid for 7 days to choose their password. |
| `open` | Anyone can create an account. |
| `closed` | No more sign-ups, except a direct invitation from the administrator. |

Request mode needs `ADMIN_EMAIL` (otherwise it behaves like `closed`). On a
fresh instance, the first account signs up freely: that's the
administrator's.

```bash
nano /opt/taskflow/.env     # REGISTRATION_MODE=candidature and ADMIN_EMAIL=you@example.com
systemctl restart taskflow
```

From the Access requests page, the administrator can also **invite** an
address directly, resend or cancel an invitation. The page only shows
requests and totals (accounts, space used, free disk), never the content of
an account.

Request data: no IP address; an unconfirmed request is erased after 48 h, a
declined request or an unused invitation after 30 days, an accepted request
as soon as the account is created.

The legacy `ALLOW_REGISTRATION=false` still closes everything.

You also get an email about requests waiting for more than 3 days
(`CANDIDATURE_REMIND_DAYS`), and people who agreed to it receive a
three-question email 21 days after signing up (`FEEDBACK_AFTER_DAYS`). The
Access requests page can also suspend an account (address typed by hand) and
add a private note to a request.

### Knowing who signs up

There is no admin account list in the interface: nobody sees the list of
accounts from the browser, not even you. To follow sign-ups, set in `.env`:

```
ADMIN_EMAIL=you@example.com
```

You then get an email for each new account: address, time, connection
origin, total number of accounts, and the command to run to delete that
account if the sign-up was unexpected.

The origin is the IP address seen by the service. Behind a tunnel or reverse
proxy, it's the proxy's address unless the `X-Forwarded-For` header is
passed on: a hint, not proof.

To see the list at any time, from the server:

```bash
cd /opt/taskflow && .venv/bin/python delete_account.py
```

Without an argument, the script lists accounts with their creation date and
number of tasks, without deleting anything.

### Deleting an account yourself

The interface lets everyone delete their own account. For the other cases --
unreachable person, unwanted sign-up, test account:

```bash
cd /opt/taskflow
.venv/bin/python delete_account.py address@example.com
```

The script shows what the account contains and asks you to type the address
again before acting. It also removes attachments from disk, which the SQL
cascade would leave behind.

Make a copy of the database first if there's the slightest doubt:

```bash
sqlite3 /opt/taskflow/data/taskflow.db ".backup /root/before-deletion.db"
```

### Forgotten password

Everyone resets it on their own: "Forgot password" link on the login page.
A link valid for 1 hour is emailed; it works once, and using it signs out
every device on the account. The page answers the same whether the address
has an account or not: it doesn't reveal who is registered.

If the person no longer has access to their mailbox (or SMTP is down), reset
it yourself from the server, after checking in person that the request
really comes from them:

```bash
cd /opt/taskflow
runuser -u taskflow -- .venv/bin/python reset_password.py address@example.com
```

The script asks for the new password twice, without showing it, and signs
out every device on the account. Without an argument, it lists accounts.
`runuser -u taskflow` runs it as the service user: run as root, it could
create database files the service can no longer modify.

Send the password through a separate channel and ask the person to change
it in **Settings > Account** as soon as they log in.

### What a new account gets

Three categories, each with a "Type" field and five deliberately broad
options:

| Category | Type options |
|---|---|
| **Work** | Meeting, Project, Client follow-up, Writing, Other |
| **Personal** | Home, Appointment, Family, Leisure, Other |
| **Administrative** | Bills, Taxes, Banking, Insurance, Other |

A French account gets Travail, Personnelle and Administratif with the same
options in French. The types are what the estimate learns from, so it's
worth adapting them to your own work. Everything can be changed from
the account settings. Existing accounts keep their categories. The templates are in `app/models.py`, constant
`DEFAULT_FIELDS`.

---

### Sign in with Google (optional)

A "Continue with Google" button on the login page. Taskflow only receives
the address, the first name and the Google account ID: no access to emails,
files or calendar, and no token is kept.

**1. Create the OAuth client at Google** (free):

1. https://console.cloud.google.com: create a project (e.g. "Taskflow").
2. *APIs & Services > OAuth consent screen* ("Google Auth Platform"):
   type **External**, app name "Taskflow", support address, your domain,
   links to `https://taskflow.yourdomain.tld/confidentialite`.
   Scopes: only `openid`, `email`, `profile` (no Google verification is
   needed for those). Switch the app **to production**, otherwise only
   "test users" can sign in.
3. *Credentials > Create credentials > OAuth client ID*:
   type **Web application**, authorised redirect URI:
   `https://taskflow.yourdomain.tld/auth/google/retour` (exactly, no
   trailing `/`).
4. Copy the **client ID** and the **client secret**.

**2. Put them in `/opt/taskflow/.env`**, then restart:

    GOOGLE_CLIENT_ID=1234567890-xxxx.apps.googleusercontent.com
    GOOGLE_CLIENT_SECRET=GOCSPX-xxxx
    systemctl restart taskflow

**3. The logo**: Google's branding rules require their official "G".
Download it from https://developers.google.com/identity/branding-guidelines
(SVG) and put it at `app/static/img/google-g.svg`. Without that file, the
button shows no logo.

**4. Firewall**: the server calls `https://oauth2.googleapis.com` (outbound
port 443) to check each sign-in.

What the button does:

- Google account already linked: direct sign-in;
- Taskflow account with the same address, confirmed on both sides: the two
  are linked automatically, and an email informs the owner;
- Taskflow account with that address but never confirmed: refused (someone
  may have created it with someone else's address); use "Forgot password"
  first;
- no account, `candidature` mode: request form with the address already
  verified (no confirmation link). Until the request is handled, the button
  shows "your request is waiting for approval". Once accepted, the button
  creates and opens the account directly;
- an account created this way has no password: Settings > Password >
  "Get the link". Google can't be unlinked before that.

## 7. Configure email

**From the browser.** On a fresh instance, as long as no account exists and
`SMTP_HOST` is empty, the login page first opens *First launch: sending
emails*: SMTP server, port, security (STARTTLS, SSL/TLS or none), username,
password, sender and recipient of notices (`ADMIN_EMAIL`). "Save and send a
test" shows the exact cause of a failure. "Skip this step" leaves emails in
the logs.

Later, the administrator account gets back there through *Settings > About >
Sending emails*, by entering its Taskflow password again (changing the
outgoing server redirects every email, password links included: a stolen
session must not be enough). Values are kept in `data/mail-config.json`
(mode 600) and **take precedence over `.env`**; the "Go back to the .env
values" button deletes that file. No restart is needed.

**Or in `.env`**. One sending account for the whole instance:

```
SMTP_HOST=mail.example.tld
SMTP_PORT=587
SMTP_USER=notify@example.tld
SMTP_PASSWORD=...
SMTP_FROM=Taskflow <notify@example.tld>
SMTP_STARTTLS=true
```

Then `systemctl restart taskflow`.

**These values are not shown anywhere in the interface.** Users see a
"Send a test email" button and a plain result ("sent" / "failed, tell the
administrator"), nothing more. The exact cause of a failure -- server,
username, port, TLS -- goes to the logs:

```bash
journalctl -u taskflow -n 50 --no-pager | grep -i mail
```

**Most common trap**: editing `.env` without restarting the service. Values
are read at startup.

As long as `SMTP_HOST` is empty, reminders are written to the logs instead
of being sent. Handy to test the install without a mail server.

### Keep an eye on

Every email goes out from **your** sending address. If the number of
accounts grows, watch the volume and reputation of that sender: a reminder
that always lands in spam is useless.

---

## 8. Backups

Two things to back up: the database, and the attachments folder. The
database only holds file names, not their content.

```bash
sqlite3 /opt/taskflow/data/taskflow.db ".backup /root/taskflow-$(date +%F).db"
tar -czf /root/taskflow-uploads-$(date +%F).tar.gz -C /opt/taskflow/data uploads
```

`.backup` makes a consistent copy even while the app is writing, unlike a
plain `cp`. As a daily cron job:

```bash
cat > /etc/cron.d/taskflow-backup <<'CRON'
0 3 * * * root sqlite3 /opt/taskflow/data/taskflow.db ".backup /root/backups/taskflow-$(date +\%F).db"
5 3 * * * root tar -czf /root/backups/uploads-$(date +\%F).tar.gz -C /opt/taskflow/data uploads
CRON
```

A database restored without its `uploads` folder is still usable: tasks are
intact, only the thumbnails show a missing file.

---

## 9. HTTPS

As soon as the instance leaves the local network, you need HTTPS: otherwise
every account's password travels in clear text.

Two approaches. **Cloudflare Tunnel**: nothing to open on the router, the
certificate is handled. Or **nginx + certbot**:

```nginx
server {
    listen 80;
    server_name taskflow.yourdomain.tld;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
ln -s /etc/nginx/sites-available/taskflow /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
certbot --nginx
```

`nginx -t` checks the syntax before reloading: a typo won't take the service
down.

Once HTTPS is in place, set `SECURE_COOKIES=true` in `.env`. **Not before**:
on an HTTP instance, the browser refuses the cookie and nobody can log in
any more.

---

## Updating

**From the interface.** *Settings > About > Update* (administrator account)
shows the latest GitHub release of the `UPDATE_REPO` repository and installs
it in one click. The download is done by the root service
`taskflow-update`, not by the application: the app only passes on a version
number. The sha256 checksum published with the release is verified, then
the archive follows the same path as an archive dropped in with `scp`
(automatic rollback to the previous version if the new one doesn't start).
The check runs every `UPDATE_CHECK_HOURS` hours, or with "Check now".

Installed with the Proxmox script: type `update` in the container console
(the button isn't installed there).

**Publishing a release** (maintainer):

```bash
bash build.sh        # tests, then dist/taskflow-vX.Y.Z.tar.gz and its .sha256
git push
gh release create vX.Y.Z dist/taskflow-vX.Y.Z.tar.gz dist/taskflow-vX.Y.Z.tar.gz.sha256 \
   --title vX.Y.Z --notes "..."
```

The tag (`vX.Y.Z`), the archive name and the version at the top of
`CHANGELOG.md` must match: the service refuses an archive whose changelog
announces another version.

**Testing with a private repository.** Create a *fine-grained* GitHub token
limited to the repository, permission *Contents: Read-only*, then in the test
instance's `.env`: `UPDATE_REPO=owner/repo` and `UPDATE_GITHUB_TOKEN=...`,
and `systemctl restart taskflow`. The token is only sent to the GitHub API,
never to the storage the download is redirected to.

**By hand**:

```bash
# from the extracted folder of the new version
bash install.sh
```

The script backs up the database to
`/opt/taskflow/data/taskflow.db.avant-YYYYMMDD-HHMMSS`, replaces `app/`, keeps the
`.env`, and restarts the service. At startup, the application adds any
missing columns and tables by itself (`app/db.py`, function `_migrate`).

Rolling back:

```bash
systemctl stop taskflow
cd /opt/taskflow/data
ls -1t taskflow.db.avant-*                          # most recent first
cp taskflow.db.avant-YYYYMMDD-HHMMSS taskflow.db
rm -f taskflow.db-wal taskflow.db-shm               # SQLite journals of the replaced database
chown taskflow:taskflow taskflow.db
systemctl start taskflow
```

The two `rm` files are SQLite's working journals: left in place, they
would be replayed on top of the restored copy. `chown` gives the file back
to the service account.

### Changelog

Each install deploys `CHANGELOG.md` to `/opt/taskflow` and emails the versions
that are new since the previous one to the `CHANGELOG_EMAIL` address in
`.env`. The first email holds the whole history. It goes through the SMTP
server already set up for reminders; if it fails, it is retried at the next
install.

```bash
cd /opt/taskflow
.venv/bin/python send_changelog.py --dry-run   # preview without sending
.venv/bin/python send_changelog.py --all       # resend the whole history
```

## Protecting open sign-up

Settings in `.env` (see `.env.example` for details):

- `REQUIRE_EMAIL_VERIFICATION=true`: confirmation link at sign-up.
  Without SMTP, the link is written to `journalctl -u taskflow`.
  An account never confirmed is deleted after `UNVERIFIED_DELETE_DAYS` days.
- `RATE_LIMIT_ENABLED=true`: limits login, sign-up and email-sending
  attempts. Counters live in memory only.
- `USER_QUOTA_MB=200`: total attachment space per account.
- `CSP_MODE=enforce`: if a page misbehaves after an update, switch to
  `report`, restart, and look at the browser console (F12): every block is
  described there.

### Checking what Taskflow sees of visitors' addresses

Log in with the `ADMIN_EMAIL` account from the Internet (mobile data, for
example, not from your LAN), then open **Settings > About**. The
"Diagnostics: visitor address" block shows the address in use and where it
came from. If it's your public IP, all is well. If it's an address in 10.x,
172.16-31.x, 192.168.x or 127.x, Taskflow only sees the tunnel: account
protection still works, but not the per-address sign-up limit.

---

## First login

An account that has never closed the introduction is sent to **/welcome**
instead of the dashboard. The reason is simple: a new account's dashboard
shows nothing but zeros, and an explanation squeezed between empty cards
makes it look like nothing works.

From that page, two paths: read, or start the **guided tour**.

### The guided tour

Eleven steps across the dashboard, the task form, activities, planning and
settings. A spotlight highlights the element being discussed, a bubble
explains it, bubbles slide from one to the next, and the tour changes page on
its own. At the end it brings you back to the dashboard. It can be stopped at
any time and restarted from **Settings > Take the guided tour again**.

Two technical points to know before touching it (`app/static/tour.js`):

- **progress lives in localStorage**, not in memory. Each page change reloads
  the window, and any in-memory state would disappear with it;
- **steps point at their target with `data-tour`**, never with a CSS class.
  A class changes at the first visual rework, and the tour would point at
  nothing without anyone noticing. The test suite checks that each declared
  step finds its anchor in the templates: moving a block without its
  attribute makes the tests fail.

A step whose target is missing is skipped rather than blocking.

### Welcome email and introduction

A brand-new account gets two things:

- a **welcome email** to its login address, summing up what the tool does.
  It also works as a test: if it arrives, reminders will arrive;
- an **introduction on the dashboard**, which closes with a button and comes
  back from **Settings > Introduction to the tool**.

Both share the same content (`app/welcome.py`, constants `FEATURES` and
`FIRST_STEPS`): two separate texts would drift apart at the first edit.
That's where to add a line when a new feature deserves a mention.

The email is sent **in the background**, about ten seconds after sign-up
(`WELCOME_DELAY_SECONDS` in `.env`, 0 to send immediately). Two reasons for
the detour:

- the welcome page shows immediately, without waiting for the mail server.
  A synchronous send could leave the browser spinning for up to 20 seconds
  if SMTP answers badly;
- the notification doesn't pop up on the phone while the person is still
  filling in the form.

A failed send never prevents the account from being created: the person is
in front of their browser, and the panel tells them the same thing. The
failure goes to the logs.

**Accounts created before the mail server was set up**: their welcome email
was written to the logs instead of being sent, and it won't go out on its
own. The **Settings > Email it to me** button resends it on demand. It's also
where to reread it months later.

In order, on a fresh instance: set up SMTP, test sending, **then** open
sign-ups. Otherwise every new account will have to go through that button.

---

## Deleting an account

**Settings > Delete my account.** Two locks: the password (a session left
open on a shared computer must not be enough) and the word `DELETE` (or
`SUPPRIMER` in French) to type again (against reflex clicks).

What goes: the account, its tasks, its categories and fields, its activities,
its time slots, its steps and its attachments -- files on disk included.
Other accounts are not touched.

**There is no recycle bin.** The only possible restore goes through the
server-side database backup:

```bash
systemctl stop taskflow
cp /root/backups/taskflow-YYYY-MM-DD.db /opt/taskflow/data/taskflow.db
rm -f /opt/taskflow/data/taskflow.db-wal /opt/taskflow/data/taskflow.db-shm
chown taskflow:taskflow /opt/taskflow/data/taskflow.db
systemctl start taskflow
```

That copy restores **the whole instance** to the backup date, not just the
deleted account: other accounts would lose what they did since. Only worth
considering for an accidental deletion noticed right away.

---

## Link previews when sharing

Pages declare Open Graph tags: a link pasted into a messaging app shows the
title, a description and the icon. Without them, only the title appears --
the favicon is never used for previews.

The image and the address come from `BASE_URL`, so they must be absolute and
reachable from outside. If the preview stays empty, first check that this
address opens from a mobile network:

```bash
curl -sI https://YOUR_DOMAIN/static/icon-512.png | head -1
```

Messaging apps **cache previews**, sometimes for several days. A link shared
before these tags were added will keep showing without an image: test with a
slightly different address (`.../login?v=2`) to force a fresh read.

---

## "Form expired or invalid"

This refusal comes from the CSRF check: the form's token doesn't match the
session's. Three causes, by frequency.

**An app's built-in browser.** Opening the link from Instagram, Facebook or
Messenger launches an internal browser that often blocks cookies. The error
page says so and suggests reopening in Safari or Chrome. It's the most
frequent cause when only newcomers are blocked.

**An HTML page cached by an intermediary.** If Cloudflare or a reverse proxy
keeps the login page, every visitor receives the first visitor's token, and
the `Set-Cookie` gets lost on the way. The application sends
`Cache-Control: no-store` on every HTML page to prevent it. To check on the
Cloudflare side:

```bash
curl -sI https://YOUR_DOMAIN/login | grep -i "cf-cache-status\|cache-control"
```

`cf-cache-status: DYNAMIC` or `BYPASS` is correct. A `HIT` means a cache rule
to turn off for this domain.

**A page left open too long**, or a session expired after 14 days. Reloading
is enough.

Refusals are logged with their cause:

```bash
journalctl -u taskflow | grep CSRF
```

`session absente` points to a cookie problem, `jeton different` to an
outdated or cached page.

---

## Reminders: when do they go out?

Three settings, **Settings** page:

| Setting | Role |
|---|---|
| **First reminder (days before the deadline)** | Opens the window. `2` = reminders start 2 days before. `0` = on the day. |
| **Sending time** | Time at which the reminder goes out each time. |
| **Then, remind again** | Every day, every other day, every 3 days, every week, or a custom value. |

Example: deadline Friday 6 pm, first reminder 2 days before, time 7:30 am,
repeat every 2 days. An email goes out Wednesday 7:30, another Friday, then
Sunday, Tuesday... until the task is done.

Repeats **stop 14 days after the deadline**: a forgotten task doesn't send an
email every morning until the end of time. Constant
`MAX_DAYS_AFTER_DEADLINE` in `app/scheduler.py`.

Two details that avoid surprises:

- **15-minute precision.** The scheduler runs every `REMINDER_CHECK_MINUTES`
  minutes. A reminder set for 7:30 therefore goes out between 7:30 and 7:45.
- **Counting is done in calendar days**, not hours. Otherwise a send at 7:35
  on Monday would block the one at 7:30 on Tuesday, since 24 h hadn't passed.

Changing a task's deadline resets its counter.

No reminder goes out on your days off (leave, public holiday, office
closure): see [Days off](#days-off).

### Settings for one particular task

The **Reminders** block of the task form lets you step outside the account
settings. A field **left empty falls back on the account setting**, so you
can change only the time, or only the frequency.

Careful: **0 days before is not the same as an empty field**. `0` means
"remind me on the day", empty means "use my general setting". The code tells
them apart with an `is not None` test rather than a truthiness test
(`app/models.py`, `eff_*` methods).

### Each account, its own address

A reminder **always** goes to the login address of the task's owner. It's the
only address the application knows.

The "Run reminders now" button in the settings **only triggers your own
reminders**, never those of other accounts. The automatic job covers
everyone.

---

## Deletion log and restores

A restored backup brings data back as it was on its date, **including that of
an account deleted since**. Without an outside record, the deletion would be
silently undone.

The log records each erasure (account or task) in a JSON file, one line per
event, with the bare minimum: address, date, reason. Not the content --
keeping what was just erased would be absurd.

**It must live outside the backed-up volume.** On an LXC container:

```bash
mkdir -p /srv/taskflow-journal
pct set <CTID> -mp0 /srv/taskflow-journal,mp=/var/lib/taskflow-journal
```

Then in `.env`:

```
DELETION_LOG_PATH=/var/lib/taskflow-journal/deletions.jsonl
```

Remember to exclude this path from your host-side backups: restored with the
rest, it would have forgotten what it needs to replay.

### After a restore

Before putting the service back online:

```bash
systemctl stop taskflow
cd /opt/taskflow
.venv/bin/python reapply_deletions.py            # shows what would be done
.venv/bin/python reapply_deletions.py --faire    # applies it
systemctl start taskflow
```

Without `--faire`, the script writes nothing. The command is often typed in
the rush of bringing a service back, and a deletion launched by mistake can't
be undone.

A failure to write the log never interrupts a deletion: refusing to erase an
account because a disk is full would mean holding on to the data of someone
who asked for it to be erased. The failure is logged, and that deletion will
have to be replayed by hand.

---

## Dormant accounts

Keeping forever the data of someone who never comes back has no
justification: it stays exposed to a leak for nothing.

Two steps, never one. After `INACTIVE_WARN_DAYS` without logging in, an email
warns and gives the deletion date. After `INACTIVE_DELETE_DAYS`, the account
goes -- **provided** it received its warning at least 14 days earlier.

This second safeguard matters as much as the first: if the email didn't go
out (SMTP down, invalid address), the deletion doesn't happen. Erasing
without warning would be worse than keeping too long.

Logging in once resets everything: `last_login_at` is updated and the warning
cleared. This date is the only usage trace kept -- one date, overwritten at
each login, no IP and no pages viewed.

The job runs once a day, at 4:20 am.

---

## Server settings

### Access log

The systemd unit starts uvicorn with `--no-access-log`. Without that option,
every requested URL is written to the log -- **including the calendar feed
address**, which contains a token that acts as a password. It ended up in
clear text in `journalctl` at every calendar refresh, hundreds of times a
day. Application errors are still logged.

### System log retention

Logs contain email addresses (reminders, warnings). Keeping them forever
contradicts the announced retention period:

```bash
mkdir -p /etc/systemd/journald.conf.d
cat > /etc/systemd/journald.conf.d/retention.conf <<'CONF'
[Journal]
MaxRetentionSec=90day
SystemMaxUse=200M
CONF
systemctl restart systemd-journald
```

`MaxRetentionSec` erases entries older than 90 days, `SystemMaxUse` caps the
total size. To check:

```bash
journalctl --disk-usage
journalctl -u taskflow --since "90 days ago" | head -1
```

---

## Privacy and legal notice

Public page **/confidentialite**, linked at the bottom of the login page and
of the settings. Public on purpose: someone you send a link to must be able to
read what happens to their data **before** creating an account.

To fill in `.env` before opening sign-ups:

```
LEGAL_OPERATOR=Your name
LEGAL_LOCATION=Your city
LEGAL_CONTACT=you@example.com
BACKUP_RETENTION_DAYS=90
```

By default the page stays **generic**: no location, no service in front of
the site, no named supervisory authority, no backup encryption claimed. Each
statement is only added if you fill it in:

```
LEGAL_CDN=Cloudflare                       # service in front of the site
LEGAL_AUTHORITY=CNIL|https://www.cnil.fr   # supervisory authority
BACKUP_ENCRYPTED=true                      # encrypted backups
LEGAL_NONPROFIT=true                       # free, personal capacity
```

`BACKUP_RETENTION_DAYS` must match the **real** retention of your backups.
Announcing 90 days on the page and keeping 365 on the server would make the
statement false, which is worse than announcing nothing.

The page covers the data collected, who can access it, subprocessors (mail
provider, backup provider, and the service in front of the site if any), the
retention period, the session cookie, and the three rights: get a copy,
correct, erase.

---

## Downloading your data

**Settings > Account > Download my data** produces a ZIP containing
`donnees.json` (tasks, categories, activities, time slots, days off,
settings) and the `fichiers/` folder with attachments under their original
names.

The JSON is readable in any editor: plain dates, minutes as integers.
Everything is assembled in memory, with no temporary file to clean up.

It's the safety net before "Delete my account", which has no recycle bin.

---

## The Settings page

Cards grouped into four sub-sections, in the spirit of Gmail's settings:

| Tab | Content |
|---|---|
| **Personalisation** | Appearance, Categories, Reminders and capacity, Days off |
| **Notifications and calendar** | Sending emails, Calendar feed (ICS) |
| **Account** | Password, Accuracy of your estimates, Download my data, Delete my account |
| **About** | Introduction to the tool, Feedback, and for the admin: updates, email setup, access requests |

All the cards one after another made an endless page where "Delete my
account" sat next to the colour picker. The grouping follows intent, not the
order things were written in.

Three implementation points:

- **everything is rendered by the server**, switching tabs makes no network
  call. Without JavaScript, all cards show one after another: less pretty,
  fully usable;
- **the current tab is remembered** in the browser, and reflected in the
  address (`/settings#compte`). Most forms on this page reload `/settings`:
  landing back on the first tab after each save would be annoying;
- **the guided tour opens the tab** before pointing at an element inside it
  (`tfOngletOuvrir`). A hidden element measures zero by zero, and the
  spotlight would land in a corner of the screen.

---

## Project templates

When someone creates a project, the **Category** list offers templates:
**Party** (tasks plus a budget: prices, groups of guests, payments,
expenses) and **General** (tasks only). A template decides whether the
project gets the budget page, and which examples its fields show.

To add your own -- a group trip, a wedding, a house move -- see
**[Creating your own project template](docs/project-templates.md)**: one
entry in `app/modeles_projet.py`, its translations, and the tests to check
it.

---

## Days off

**Settings > Personalisation > Days off.** Three kinds:

| Kind | Example |
|---|---|
| **Leave** | A week of holiday, a day off |
| **Public holiday** | Christmas, national holidays -- can repeat every year |
| **Office closed** | The year-end closure, from one date to another |

A day off counts as a non-working day everywhere: its capacity is zero on the
dashboard, the calendar and the planning, which never suggests moving work
onto it. Reminders and the morning summary pause on those days (optional),
and the summary lists upcoming days off so they don't catch you by surprise.

When two kinds overlap, the public holiday wins over leave, which wins over
the office closure: it's the label shown on that day.

---

## Appearance

**Settings > Appearance.** Light theme, dark theme, or "same as my system",
which switches on its own in the evening. Seven accent colours, used by
buttons, active links and load bars.

The choice lives on the account, not in the browser: someone moving from
phone to computer finds their setting again. A setting you have to redo on
every device isn't a setting.

Two details that explain the code:

- **the colour is a closed list** (`ACCENTS` in `app/main.py`). An accent
  that's too light would make the white text on buttons unreadable, and
  nobody checks contrast before choosing. Both values are re-validated on the
  server: they end up in an HTML attribute and a CSS variable;
- **button hover is computed** (`filter: brightness`) rather than hard-coded.
  A fixed shade would clash with six colours out of seven.

The dark theme comes down to redefining eight CSS variables. That's the
payoff for avoiding hard-coded colours across the whole stylesheet.

---

## User feedback

A box at the bottom of the settings lets people write to whoever hosts the
service. Each message is emailed to `ADMIN_EMAIL` **and** saved in the
database: an email can get lost, and lost feedback is feedback you'll never
know you received.

```bash
cd /opt/taskflow
.venv/bin/python feedback.py              # unhandled feedback
.venv/bin/python feedback.py --tous       # the whole history
.venv/bin/python feedback.py --traite 12  # mark feedback 12 as handled
```

Feedback survives the deletion of the account that wrote it: the address is
copied at sending time, so the need expressed stays readable.

---

## Postponing a task

A **+1 d** button on each list row, and on the task form a **Postpone** block
with +1 day, +3 days, +1 week, +1 month and a free field.

Two rules to know:

- **a deadline already past restarts from today**, not from its old date.
  Otherwise postponing a task ten days late three times would leave it in the
  past, and the button would seem to do nothing;
- **the time is kept**: a task due at 5 pm stays at 5 pm.

The reminder counter restarts from zero, as with any deadline change.

---

## Turning emails off

**Settings** page, two independent switches: **Email reminders** and
**Morning summary**. Both states are spelled out, the highlighted pill shows
the current position.

Technically these are two radio buttons rather than a checkbox: an unchecked
box sends nothing to the server, which makes "no" indistinguishable from a
missing field. Here a value is always sent.

Turning reminders off doesn't stop the summary or the test email; turning
both off is enough to receive nothing, without deleting the account.

---

## Morning summary

One email a day, at the time chosen in the settings (9 am by default). It
holds what's overdue, what's due today, the day's activities, and the load
compared with available capacity.

Separate from per-task reminders: the reminder says "this deadline is
coming", the summary says "here's your day". Its tracking lives on the
account (`digest_sent_at`), not on tasks -- otherwise the 9 am send would
reset the reminder counter and block the 7:30 one the next day.

**Nothing to report = no email.** An empty summary every morning becomes an
email you no longer open. The send date is still recorded, otherwise the next
pass at 9:15 would see a task created in the meantime and send a "morning
summary" at noon.

It can be turned off on its own, without touching reminders.

---

## How learned estimates work

1. You create a task with a category, a type, a quantity and a duration.
2. When you finish it, you enter the **time actually spent** (or the timer
   does it for you).
3. Next time, the duration field fills itself with a **weighted average of
   the last 12 comparable tasks** -- recent ones weigh more
   (`app/estimator.py`, constant `DECAY`).
4. Durations are brought back **to one unit** before averaging, then
   multiplied again by the requested quantity.
5. Outliers (more than 3x the median) are left out.

### The three levels of precision

The application searches from finest to coarsest, and stops at the first
level where it has at least 2 completed tasks:

| Level | Based on | Message shown |
|---|---|---|
| 1 | Same category **and** same type | "3 task(s) of the same type" |
| 2 | Same category, all types | "5 task(s) in this category" |
| 3 | All categories | "last 8 tasks, all categories" |

With nothing completed, no suggestion: it's up to you to estimate.

### Entering a duration

One-click presets (30 min, 1 h, 2 h, 4 h, 8 h) cover most cases, and the box
at the end of the row takes any value: `45`, `1h30`, `2h15`, `90min`. Presets
keep durations comparable with each other, which makes learning noticeably
more stable than values like 37 or 52 minutes. The preset list is in
`app/utils.py`, constant `DURATION_CHOICES`.

The dashboard also shows your **bias**: do you consistently under- or
over-estimate? It's often the most useful piece of information.

---

## Categories and fields

**Settings** page: rename, change the colour, add, delete.

Renaming breaks nothing: tasks are linked by ID, not by name. Deleting a
category **deletes no task**: the tasks concerned go back to "no category".

Each category can ask for extra information when a task is created. Three
possible roles:

| Role | Effect on the estimate |
|---|---|
| **Type** | Main reference point. The application learns the time of each type separately. One per category. |
| **Quantity** | Multiplies the estimate. Durations are learned **per unit**, so a 10-unit task doesn't swamp the average. One per category. |
| **Information only** | Stored and shown in the email, no effect on the calculation. |

If a value isn't in the list, choosing **Other...** opens a free field, and
the value typed is added to the options for next time.

---

## Activities: things that take time without being work

Sport, appointments, classes. An activity **takes time away from what's
available** instead of adding to the load. That's the key distinction: 1 h 30
of sport on a 6 h day leaves 4 h 30 of possible work, and that's the figure
the dashboard, the calendar and the planning use.

Adding sport to the load would show "day full" when the fullness doesn't come
from work.

An activity has no actual duration, no timer and no steps, and **never feeds
the estimate learning**: a weekly volleyball game mixed with tasks would make
the estimator believe you can do something in 1 h 30 every Tuesday.

The **type** (Sport, Appointment, Personal, Family, Paperwork) is used for
sorting and for the colour on the calendar. The list isn't closed: choosing
**Other...** opens a free field, and the value typed is offered again next
time -- "Physio", "Guitar lesson", "Volunteering". These types belong to the
account: they don't show up for others.

Four rhythms: once, daily, weekly, monthly, with a configurable interval
(every N days / weeks / months). Occurrences aren't stored: they are computed
on display from the rule. A cancelled session can be "skipped" without
breaking the series.

---

## Planning: assisted replanning

Two questions, one underlying calculation -- free capacity day by day.

**"Does my week add up?"** Days over capacity are flagged, and for each one
the application suggests concrete moves.

**"When can I commit to this?"** Free capacity is added up day after day
until the requested work is absorbed.

Three principles:

- **Nothing moves on its own.** The application suggests, you approve.
- **Moving forward comes first**: bringing a task forward keeps the promise
  made, pushing it back puts it at risk.
- **Rest days count as zero.** They come from your settings, days off
  included.

Everything overdue is stacked on today: it's work to do now, not on the date
it should have been finished.

---

## Time tracking

All the learning rests on the time actually spent. Entered from memory at the
end of the week, it's approximate, and so is the estimate built on it.

**The timer.** *Start the timer* button on the task form. The count appears in
the top bar and **follows you from page to page**: it lives outside the
auto-refreshed area, and its state is rechecked every 30 seconds. A timer
started on the phone therefore shows on the computer without reloading.

**One timer at a time.** Starting one elsewhere automatically stops the
previous one and says so. Two slots running in parallel would add up to more
time than was really spent.

**Manual entry**, for when the app wasn't at hand: date, start time, end
time, note. A slot that ends before its start time is read as crossing
midnight -- 10 pm to 1 am is three hours. Over 16 h in a row, the entry is
refused: it's almost always a typo.

**What counts**: as soon as there is at least one slot, the actual duration
is their sum, and the "Actual duration" field is ignored. One source of truth
at a time.

---

## Recurring tasks

When you finish a recurring task, the next one is created automatically: same
category, type, quantity, estimated duration, reminder settings and steps
(unchecked). The actual duration isn't copied.

The starting point of the calculation is the important choice:

| Setting | Effect | Good for |
|---|---|---|
| **From the planned deadline** | The rhythm stays regular even if you fall behind | Rent, backup on the 1st of the month, tax returns |
| **From the completion date** | The interval is always respected | Oil change every 6 months, maintenance |

If an occurrence is finished very late, the code moves forward one cycle at a
time until it lands in the future, rather than creating a task that's born
overdue.

---

## Steps, attachments, search

**Steps**: paste several lines at once, one step is created per line. The
arrows move a step up or down one notch. Ticking a box doesn't require saving
the whole task.

**Attachments**: JPG, PNG, WEBP, GIF, HEIC, PDF, 10 MB max (`MAX_UPLOAD_MB`).
Files are stored **on disk**, in `/opt/taskflow/data/uploads`, not in the
database. Two precautions in the code: the original name is never used on
disk (a file called `../../something` can't make it write elsewhere), and the
list of accepted types is closed.

**Search**: field in the top bar, two characters minimum. It covers titles,
notes and types, completed tasks included -- finding what you did last year
is the main use case. It never leaves the account.

---

## Calendar feed (ICS)

Settings -> **Calendar feed (ICS)** -> **Turn on the feed**. The address you
get can be added to Google Calendar, Apple Calendar, Thunderbird or your
phone's calendar. It looks like:

```
https://taskflow.yourdomain.tld/feed/<token>.ics
```

The part before `/feed/` comes from `BASE_URL` in `.env`. If it shows a
private IP like `http://192.168.1.50:8000`, the address will work at home but
not from a phone on mobile data: fix `BASE_URL` then restart the service.

Each task becomes a slot: it **starts at the deadline minus the estimated
duration** and ends at the deadline. A 3 h task due at 5 pm therefore takes
2 pm - 5 pm, which gives a realistic view of the day rather than a dot at
5 pm. Activities go out with their repeat rule (RRULE).

**The address acts as a password.** A calendar can't authenticate, so the
secret is in the URL. The feed is read-only. Don't publish it; if in doubt,
**Regenerate the address** invalidates the old one immediately.

Refreshing on Google's side often takes several hours; that's a limit on
their end. Thunderbird and Apple Calendar respect the one-hour interval
announced by the feed.

---

## Security

| Measure | What it protects |
|---|---|
| **bcrypt** passwords | A stolen database doesn't give away passwords |
| Signed session cookie, `HttpOnly`, `SameSite=Lax` | A third-party script can't read the session |
| **CSRF tokens** on every form | A malicious site can't act on your behalf |
| **Token rotation at login** | A session prepared in advance becomes invalid |
| Per-account isolation | Every query filters on `user_id` |
| `SECURE_COOKIES` | Cookie restricted to HTTPS (turn on once the certificate is in place) |

The service runs under a system account with no shell, with `ProtectSystem`,
`PrivateTmp` and `NoNewPrivileges` enabled in the systemd unit.

---

## Automatic refresh

The dashboard, the task list and the calendar update themselves every 60
seconds without reloading the page: scroll position and focus are kept.
Refreshing pauses when the tab goes to the background, when a field has
focus, and when the session has expired.

Forms are deliberately left out: replacing their content would wipe what's
being typed.

```
LIVE_REFRESH_SECONDS=60   # 0 to turn off
```

---

## Code layout

```
install.sh       automatic install
taskflow.service systemd unit
.env.example     configuration template
ct/, install/    Proxmox helper scripts (community-scripts format)
app/
  main.py        web routes
  welcome.py     welcome introduction (panel + welcome email)
  mailsetup.py   first-launch email setup page
  updater.py     update check against GitHub releases
  models.py      tables: users, categories, category_fields, tasks,
                 task_attributes, subtasks, attachments, time_entries,
                 activities, activity_skips, days_off
  db.py          SQLAlchemy connection, SQLite settings, micro-migrations
  auth.py        bcrypt hashing, session, page protection
  csrf.py        ASGI middleware, form tokens
  estimator.py   weighted average by type/category, bias, reliability
  planner.py     day-by-day capacity, move suggestions
  activities.py  expanding occurrences from rules
  scheduler.py   reminder job, with repeats
  digest.py      morning summary
  mailer.py      SMTP sending with console fallback
  icsfeed.py     ICS feed generation (RFC 5545)
  phrases.py     email footer phrases depending on the chosen tone
  utils.py       formatting (1h30, dates), duration parsing
  locales/       French and English strings
  templates/     Jinja2 pages
  static/        stylesheet, refresh, guided tour, icons
test_correctifs.py  test suite (throwaway database, doesn't touch production)
reset_password.py   reset a password from the server
delete_account.py   list and delete accounts from the server
feedback.py         read feedback left by users
reapply_deletions.py  replay deletions after a restore
app/deletions.py    deletion log, outside the database
app/inactivity.py   warning and purge of dormant accounts
```

Run the tests after a deployment:

```bash
cd /opt/taskflow
.venv/bin/pip install httpx2 openpyxl     # once: tools used only by the tests
.venv/bin/python test_correctifs.py
```

---

## Roadmap: Google Calendar sync

The `google_event_id` column already exists in the `tasks` table, so no
migration will be needed. Remaining work: Google Cloud project, Calendar API,
OAuth 2.0 credentials, a `google_credentials` table to store the refresh
token per account, then creating/updating the event each time a task is
saved. Google requires HTTPS for redirect URIs.

---

## License

MIT -- see [LICENSE](LICENSE).
