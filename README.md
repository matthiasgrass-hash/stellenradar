# Stellenradar

Job-Dashboard für Stellen bei internationalen Medizintechnik-Herstellern in Deutschland und Italien. Jede Stelle bekommt eine Passung von 0 bis 100 gegen dein Profil (Secret `PROFILE`).

## So läuft es

- **`.github/workflows/jobsearch.yml`** läuft täglich und auf Knopfdruck. Es führt `scripts/jobsearch.py` aus, speichert `site/jobs.json` und veröffentlicht `site/` auf GitHub Pages.
- **Suche:** Claude über die Anthropic-API mit Websuche, zuerst auf den Karriereseiten der Hersteller, dann auf großen Jobbörsen. In die Suche geht nur die Firmenliste, nicht dein Profil. Treffer bleiben 21 Tage in der Liste.
- **Bewertung:** Claude gegen das Secret `PROFILE`; ohne Profil per Stichwortabgleich.
- **Kosten:** API-Tokens und Websuchen pro Lauf, abgerechnet über deinen Claude-Console-Account.
- **Seite:** `site/index.html`. Der Knopf „Jobsearch“ startet den Workflow über die GitHub-API. Dafür fragt die Seite einmal nach einem Fine-grained Token mit „Actions: Read and write“ nur für dieses Repo. Das Token bleibt im Browser.

## Einrichten

1. Settings → Pages → Source: **GitHub Actions**.
2. Settings → Secrets and variables → Actions → New repository secret:
   - `ANTHROPIC_API_KEY`: API-Schlüssel aus der Claude Console (platform.claude.com)
   - `PROFILE`: Kurzfassung deines Lebenslaufs und Suchwunsch als Text
3. Actions → Jobsearch → Run workflow.

Die Firmenliste steht in `config.json`.

Eine Variante als Claude-Artifact (Indeed-Connector, Login bei claude.ai nötig) gibt es separat in Claude.
