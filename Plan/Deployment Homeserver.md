# Deployment auf dem Homeserver

## Architektur

Die App läuft komplett in Docker, unabhängig vom Rest des Servers — kein
host-seitiges Python, kein host-seitiges Postgres.

```
GitHub (main) --push--> GitHub Actions --build & push--> ghcr.io/clippy8/fokus-app:latest
                                                                  |
                                                                  v
Homeserver:  docker-compose.yml + .env  --docker compose up -d-->  [web Container] <--> [db Container (Postgres)]
```

- **GitHub Actions** (`.github/workflows/docker-publish.yml`) baut bei jedem Push nach
  `main` automatisch ein neues Docker-Image und lädt es zu GitHub Container Registry
  (GHCR) hoch. Das passiert bei GitHub, nicht auf dem Server.
- Auf dem Homeserver laufen **zwei Container** über docker-compose:
  - `web` — die Django-App, Image kommt fertig gebaut von GHCR
  - `db` — offizielles `postgres:16-alpine` Image, Daten liegen in einem Docker-Volume
- Updates sind **manuell**: neues Image bei GHCR heißt nicht automatisch neuer
  Container — das wird bewusst erst ausgelöst, wenn man es will (z.B. über den
  "Recreate/Pull"-Button im Docker-Manager oder die Befehle unten). Kein Watchtower,
  kein Cronjob, nichts Host-seitiges.
- Der Server braucht insgesamt nur **zwei Dateien** (`docker-compose.yml`, `.env`) —
  kein Code-Checkout, kein `git clone`, kein SCP des Projekts.

## Was in dieser Session gemacht wurde

1. **SQLite → PostgreSQL**
   - `psycopg2-binary` zu `requirements.txt` hinzugefügt
   - `config/settings/prod.py`: `DATABASES` liest jetzt `POSTGRES_DB` / `POSTGRES_USER`
     / `POSTGRES_PASSWORD` / `POSTGRES_HOST` / `POSTGRES_PORT` aus der Umgebung
     (lokale Entwicklung über `config/settings/dev.py` bleibt unverändert bei SQLite)
   - `docker-compose.yml` (lokal): `db`-Service (Postgres) mit Healthcheck ergänzt,
     `web` wartet jetzt auf `db: service_healthy`
   - `.env` / `.env.example`: `SQLITE_PATH` entfernt, `POSTGRES_DB/USER/PASSWORD` ergänzt
   - `.dockerignore`: `media/` ergänzt (wird jetzt per Bind-Mount persistiert statt ins
     Image gebacken)
   - Bestehende Daten aus `db.sqlite3` wurden per `dumpdata`/`loaddata` 1:1 in die neue
     Postgres-Instanz übernommen und verifiziert (Zeilenzahl je Tabelle stimmte exakt
     überein, Passwort-Hash blieb identisch)

2. **GHCR-Build-Pipeline**
   - `.github/workflows/docker-publish.yml`: baut bei jedem Push nach `main` das
     Docker-Image und veröffentlicht es als `ghcr.io/clippy8/fokus-app:latest`
   - `docker-compose.prod.yml`: reine Deployment-Datei für den Homeserver, zieht das
     fertige Image statt lokal zu bauen (kein Watchtower — Updates sind manuell)

3. **Offene Punkte**
   - Einmaliges Bootstrap auf dem Homeserver (siehe unten)
   - Bestehende Daten auf den Server migrieren, sobald er läuft

   Das GHCR-Package ist bereits öffentlich (vom public Repo übernommen) — anonymer
   `docker pull` wurde erfolgreich getestet, kein manueller Visibility-Schritt nötig.

## Einmaliges Bootstrap auf dem Homeserver

### 1. Projektordner anlegen

```bash
mkdir -p ~/fokus-app && cd ~/fokus-app
```

### 2. `docker-compose.yml` anlegen

```yaml
services:
  db:
    image: postgres:16-alpine
    env_file: .env
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 5s
      timeout: 5s
      retries: 10
    restart: unless-stopped

  web:
    image: ghcr.io/clippy8/fokus-app:latest
    env_file: .env
    environment:
      DJANGO_SETTINGS_MODULE: config.settings.prod
      POSTGRES_HOST: db
      POSTGRES_PORT: 5432
    depends_on:
      db:
        condition: service_healthy
    volumes:
      - ./media:/app/media
    ports:
      - "8000:8000"
    restart: unless-stopped

volumes:
  postgres_data:
```

(1:1 identisch mit `docker-compose.prod.yml` im Repo.)

### 3. `.env` anlegen

```
SECRET_KEY=ZKimh7C5iiadnQcyqOqlKdIZc_QGX7MpR4R5Co6X_QIHvSQhNCNcyLUS4DIx1SeUAQ0
ALLOWED_HOSTS=<LAN-IP-oder-Hostname-des-Servers>,localhost
DJANGO_SETTINGS_MODULE=config.settings.prod
POSTGRES_DB=fokus
POSTGRES_USER=fokus
POSTGRES_PASSWORD=W9bjyqBDd98z9R0U-LWvTcK0m4fNDKdm
```

`ALLOWED_HOSTS` muss die tatsächliche LAN-IP oder den Hostnamen des Homeservers
enthalten (z.B. `192.168.1.50`), sonst blockt Django die Anfragen.

### 4. Starten

```bash
docker compose up -d
```

Postgres startet, wartet gesund, dann startet die App und führt automatisch die
Migrationen aus. Danach erreichbar unter `http://<Server-IP>:8000`.

### 6. Bestehende Daten migrieren

Sobald der Server läuft: Daten-Dump wie beim lokalen Test (`dumpdata` auf dem
Entwicklungsrechner, `loaddata` im `web`-Container auf dem Server) — dafür bei Bedarf
nochmal melden.

## Updates

Wenn ein neues Image auf GHCR liegt (nach jedem Push zu `main` auf GitHub), auf dem
Server manuell:

```bash
docker compose pull web
docker compose up -d
```

— oder der entsprechende "Update/Recreate mit Pull"-Button im Docker-Manager
(Portainer, Synology Container Manager, etc.), falls lieber grafisch gearbeitet wird.
