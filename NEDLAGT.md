# Nedläggning och omstart

- **2 december 2026:** projektet stängdes ned för att få bort kostnaderna. Servern i Falkenstein
  (2.31.136.11) togs bort. Slutlig databas: `C:\Users\Axel Lundberg\capital-radar-backups\radar-final-20261202.db.gz`
  (sha256 `4f37b624561abc9f74b0cb99102cc2423c3bc79fe1e48f22168561a3e20c8e05`).
- **4 december 2026:** startat igen på en ny server: Hetzner CPX02 (1 vCPU, 1 GB RAM, 2 GB växlingsminne)
  i Helsingfors, IP `5.222.62.71`, 5,49 €/mån. CX23 var slut i alla europeiska regioner. Databasen
  återställdes från säkerhetskopian ovan. CI bygger och driftsätter igen när repo-variabeln `DEPLOY_HOST`
  och hemligheten `DEPLOY_KNOWN_HOSTS` pekar på den nya servern.

Rapport-PDF:erna (cirka 3 GB) från den gamla servern sparades inte; de hämtas igen från MFN vid behov.
Starta om från noll: se `deploy/README.md`.
