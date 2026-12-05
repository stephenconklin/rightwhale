"""One-time local setup: generate infra/.env (random password, never printed) and infra/pg_service.conf, then start the
database container. Run with any Python 3:  python3 infra/setup_db.py
Both files are git-ignored (.env, pg_service.conf). To connect from QGIS: Data Source Manager > PostgreSQL > New >
Service = rightwhale, after setting PGSERVICEFILE to infra/pg_service.conf (or copy its block into ~/.pg_service.conf)."""
import os, secrets, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
env_path, svc_path = os.path.join(HERE, '.env'), os.path.join(HERE, 'pg_service.conf')
if not os.path.exists(env_path):
    pw = secrets.token_urlsafe(24)
    with open(env_path, 'w') as f:
        f.write(f'POSTGRES_DB=rightwhale\nPOSTGRES_USER=rw\nPOSTGRES_PASSWORD={pw}\nREADER_USER=rw_reader\nREADER_PASSWORD={secrets.token_urlsafe(24)}\n')
    os.chmod(env_path, 0o600)
    print('wrote', env_path, '(password generated; not shown)')
cfg = dict(l.strip().split('=', 1) for l in open(env_path) if '=' in l)
with open(svc_path, 'w') as f:
    f.write(f"[rightwhale]\nhost=localhost\nport=5433\ndbname={cfg['POSTGRES_DB']}\nuser={cfg['POSTGRES_USER']}\npassword={cfg['POSTGRES_PASSWORD']}\n")
os.chmod(svc_path, 0o600)
print('wrote', svc_path)
docker = next((p for p in (os.path.expanduser('~/.orbstack/bin/docker'), '/usr/local/bin/docker', 'docker') if p == 'docker' or os.path.exists(p)))
r = subprocess.run([docker, 'compose', 'up', '-d', 'db'], cwd=HERE, capture_output=True, text=True)
print(r.stdout[-800:], r.stderr[-800:]); sys.exit(r.returncode)
