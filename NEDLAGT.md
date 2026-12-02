# Capital Radar är nedlagt (2 december 2026)

Projektet stängdes ned för att få bort kostnaderna. Koden finns kvar här och kan startas igen.

## Vad som stängdes
- Tjänsterna på servern (`radar`, `radar-worker`, `cloudflared`) är stoppade med `docker compose down`.
  Den timvisa insamlingen (MFN, DeepSeek-extraktion) körs inte längre.
- I CI är jobben `image` (bygge till ghcr.io) och `deploy` avstängda (`if: false`). Testerna körs fortfarande
  vid push.

## Data
- Slutlig databas: `C:\Users\Axel Lundberg\capital-radar-backups\radar-final-20261202.db.gz`
  (gzip av `radar.db`, 137 MB okomprimerad, integritetskontrollerad,
  sha256 `4f37b624561abc9f74b0cb99102cc2423c3bc79fe1e48f22168561a3e20c8e05`).
- Äldre arkiv från Railway: `C:\Users\Axel Lundberg\capital-radar-backups\railway-20261104`.
- Rapport-PDF:erna i `/data/radar-files` (3 GB) sparades inte lokalt; de är offentliga och hämtas igen från MFN.

## Starta igen
1. Skapa en server enligt `deploy/README.md` (cloud-init, Docker, användaren `deploy`).
2. Packa upp databasen till `/srv/capital-radar/data/radar.db` (ägare uid 1000).
3. Lägg in hemligheter med `deploy/set-secrets.sh` (DeepSeek, admin-token) och tunneln med
   `deploy/set-tunnel-token.sh`.
4. Ta bort `if: false` från jobben `image` och `deploy` i `.github/workflows/ci.yml`, sätt repo-variabeln
   `DEPLOY_HOST` och hemligheterna `DEPLOY_SSH_KEY` / `DEPLOY_KNOWN_HOSTS`, och pusha till `main`.
