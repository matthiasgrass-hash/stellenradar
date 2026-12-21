# Stellenradar

Kostenloses Job-Dashboard für Stellen bei internationalen Medizintechnik-Herstellern in Deutschland und Italien. Jede Stelle bekommt eine Passung von 0 bis 100.

## So läuft es

- **Workflow:** `.github/workflows/jobsearch.yml` läuft täglich und auf Knopfdruck. Es führt `scripts/jobsearch.py` aus, speichert `site/jobs.json` und veröffentlicht `site/` auf GitHub Pages.
- **Suche (kostenlos):** Adzuna-API, je Firma und Land, Stellen der letzten 60 Tage.
- **Bewertung (kostenlos):** Stichwortabgleich nach Rolle (Projektleitung, Installation), Branche (Bildgebung, Klinik), Senioritätslevel und Ort (Norddeutschland). Die Gewichte stehen in `scripts/jobsearch.py` unter `KW`.
- **Seite:** `site/index.html`. Der Knopf „Jobsearch“ startet den Workflow über die GitHub-API. Dafür fragt die Seite einmal nach einem Fine-grained Token mit „Actions: Read and write“ nur für dieses Repo. Das Token bleibt im Browser.
- **Optional, kostenpflichtig:** Mit den Secrets `ANTHROPIC_API_KEY` und `PROFILE` sucht Claude zusätzlich per Websuche auf den Karriereseiten und bewertet gegen deinen Lebenslauf.

## Einrichten

1. Kostenlos bei https://developer.adzuna.com registrieren und Application ID und Key kopieren.
2. Settings → Secrets and variables → Actions: `ADZUNA_APP_ID` und `ADZUNA_APP_KEY` anlegen.
3. Settings → Pages → Source: **GitHub Actions**.
4. Actions → Jobsearch → Run workflow.

Die Firmenliste steht in `config.json`.
