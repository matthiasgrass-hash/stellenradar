"""Sucht Stellen bei Medizintechnik-Herstellern und bewertet sie.

Kostenlos (Standard):
  Suche über die Adzuna-API (Secrets ADZUNA_APP_ID, ADZUNA_APP_KEY),
  Bewertung per Stichwortabgleich gegen Rolle, Branche und Ort.
Optional, kostenpflichtig: mit ANTHROPIC_API_KEY zusätzlich Websuche auf den
Karriereseiten über Claude und Bewertung durch Claude gegen das Secret PROFILE.
Ergebnis: site/jobs.json
"""

import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
OUT = ROOT / "site" / "jobs.json"
MODEL = "claude-opus-5-6"
TITLE_RE = re.compile(CONFIG["title_filter"], re.I)
JUNIOR_RE = re.compile(r"ausbildung|werkstudent|working student|duales|studium|praktik|intern\b|internship|tirocinio|stage\b|stagista|trainee|thesis|abschlussarbeit", re.I)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def keep(title):
    return bool(TITLE_RE.search(title or "")) and not JUNIOR_RE.search(title or "")


# ---------------------------------------------------------------- Suche
SEARCH_PROMPT = """Suche im Web nach aktuell offenen Stellen bei diesen Medizintechnik-Herstellern in Deutschland oder Italien: {firms}.
Suche zuerst auf den offiziellen Karriereseiten der Firmen (Workday, SuccessFactors, eigene Jobportale), dann auf LinkedIn, StepStone, Indeed oder der Jobbörse der Arbeitsagentur.
Gesucht sind Rollen wie Project Manager, Senior oder Lead Project Manager, Projektleiter, Installation Project Manager, Program Manager, Implementation Manager, Service Project Manager, Project Manager Installation / Site Planning.
Nimm nur Anzeigen auf, die du in den Suchergebnissen wirklich siehst, mit ihrer Adresse. Erfinde nichts, lass erkennbar abgelaufene Anzeigen weg und keine Praktika oder Studentenjobs.
Antworte am Ende NUR mit einem JSON-Array, höchstens 12 Einträge:
[{{"title":"…","company":"…","loc":"Stadt","country":"DE oder IT","date":"YYYY-MM-DD oder leer","url":"https://…","source":"Karriereseite oder Name der Jobbörse"}}]"""


def discover(client, firms, status):
    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 8}]
    messages = [{"role": "user", "content": SEARCH_PROMPT.format(firms=", ".join(firms))}]
    label = ", ".join(firms)
    try:
        container = None
        resp = client.messages.create(model=MODEL, max_tokens=16000, tools=tools, messages=messages)
        for _ in range(5):
            if resp.stop_reason != "pause_turn":
                break
            container = getattr(resp, "container", None) and resp.container.id or container
            messages.append({"role": "assistant", "content": resp.content})
            extra = {"container": container} if container else {}
            resp = client.messages.create(model=MODEL, max_tokens=16000, tools=tools, messages=messages, **extra)
        if resp.stop_reason not in ("end_turn", "max_tokens"):
            raise RuntimeError(f"stop_reason {resp.stop_reason}")
        text = "".join(b.text for b in resp.content if b.type == "text")
        m = re.search(r"\[[\s\S]*\]", text)
        items = json.loads(m.group(0)) if m else []
    except Exception as e:  # noqa: BLE001 - one failing group must not stop the run
        status.append({"name": label, "source": "Websuche", "ok": False, "count": 0, "error": f"{type(e).__name__}: {str(e)[:160]}"})
        log("Suche fehlgeschlagen:", label, e)
        return []
    jobs = []
    for x in items if isinstance(items, list) else []:
        if not isinstance(x, dict):
            continue
        url, title = str(x.get("url") or ""), str(x.get("title") or "")
        cc = str(x.get("country") or "").upper()
        if not url.startswith("https://") or not title or cc not in CONFIG["countries"] or JUNIOR_RE.search(title):
            continue
        d = str(x.get("date") or "")
        jobs.append({"title": title[:200], "company": str(x.get("company") or firms[0])[:80], "loc": str(x.get("loc") or "")[:80],
                     "country": cc, "date": d if re.fullmatch(r"\d{4}-\d\d-\d\d", d) else "", "url": url,
                     "source": str(x.get("source") or "Websuche")[:40]})
    status.append({"name": label, "source": "Websuche", "ok": True, "count": len(jobs)})
    return jobs


# ---------------------------------------------------------------- Adzuna (kostenlos)
def company_match(name, employer):
    e = norm(employer)
    return all(w in e for w in norm(name).replace("&", " ").split() if len(w) > 2) or norm(name) in e


def fetch_adzuna(status):
    app_id, app_key = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
    jobs = []
    for cc in CONFIG["countries"]:
        for firm in CONFIG["companies"]:
            n = 0
            q = urllib.parse.urlencode({"app_id": app_id, "app_key": app_key, "results_per_page": 50,
                                        "what": firm, "max_days_old": 60, "content-type": "application/json"})
            url = f"https://api.adzuna.com/v1/api/jobs/{cc.lower()}/search/1?{q}"
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json"}), timeout=30) as r:
                    data = json.load(r)
                for it in data.get("results") or []:
                    employer = (it.get("company") or {}).get("display_name") or ""
                    title = re.sub(r"<[^>]+>", "", html.unescape(it.get("title") or "")).strip()
                    if not company_match(firm, employer) or not keep(title):
                        continue
                    desc = re.sub(r"<[^>]+>", "", html.unescape(it.get("description") or ""))
                    jobs.append({"title": title[:200], "company": firm, "employer": employer[:80],
                                 "loc": ((it.get("location") or {}).get("display_name") or "")[:80], "country": cc,
                                 "date": str(it.get("created") or "")[:10], "url": it.get("redirect_url") or "",
                                 "source": "Adzuna", "desc": desc[:600]})
                    n += 1
                status.append({"name": f"{firm} ({cc})", "source": "Adzuna", "ok": True, "count": n})
            except Exception as e:  # noqa: BLE001 - one failing query must not stop the run
                status.append({"name": f"{firm} ({cc})", "source": "Adzuna", "ok": False, "count": 0, "error": str(e)[:160]})
                log("Adzuna", firm, cc, e)
            time.sleep(2.5)  # innerhalb der Gratis-Grenze von Adzuna bleiben
    return jobs


# ---------------------------------------------------------------- Bewertung
KW = [  # (Muster, Punkte, Begründung) – zugeschnitten auf das Profil: Lead PM Installation Bildgebung, PMP
    (r"projekt|project", 25, "Projektleitung"),
    (r"leiter|manager|lead|head", 8, ""),
    (r"senior|lead|principal", 6, "Senior-Level"),
    (r"install|inbetriebnahme|commission|site planning|baustell|bau|construction|implement|rollout", 14, "Installation und Inbetriebnahme"),
    (r"imaging|bildgeb|mrt|mri|\bct\b|radiolog|x-ray|röntgen|nuklear|pet\b|ultraschall|ultrasound", 10, "Bildgebung"),
    (r"krankenhaus|klinik|hospital|healthcare|medizintechnik|medical", 5, "Klinikumfeld"),
    (r"kunde|customer|client", 4, "Kundenprojekte"),
    (r"pmp|budget|stakeholder|matrix", 4, "PM-Methodik"),
]
NEG = [
    (r"software|developer|entwickl|regulatory|clinical|marketing|sales|vertrieb|controller|einkauf|procurement|quality|qualität", 12),
    (r"techniker|mechaniker|facharbeiter|monteur|assistenz|sachbearbeit", 25),
]
NORTH = r"hamburg|lübeck|kiel|bremen|hannover|schleswig|niedersachsen|norddeutschland|rostock|schwerin|lüneburg"


def kw_score(j):
    t, d = norm(j["title"]), norm(j.get("desc"))
    s, why, gaps = 20, [], []
    for pat, pts, label in KW:
        if re.search(pat, t):
            s += pts
            label and why.append(label)
        elif re.search(pat, d):
            s += pts // 3
    for pat, pts in NEG:
        if re.search(pat, t):
            s -= pts
            gaps.append("andere Fachrichtung")
    loc = norm(j.get("loc"))
    if j.get("country") == "IT":
        s -= 8
        gaps.append("Italienisch evtl. nötig")
    elif re.search(NORTH, loc):
        s += 6
        why.append("Norddeutschland")
    return max(0, min(95, s)), ", ".join(dict.fromkeys(why)) or "wenig Übereinstimmung", ", ".join(dict.fromkeys(gaps))


def score_with_claude(todo, profile):
    import anthropic
    from pydantic import BaseModel

    class Item(BaseModel):
        i: int
        score: int
        why: str
        gaps: str

    class Result(BaseModel):
        items: list[Item]

    client = anthropic.Anthropic()
    for start in range(0, len(todo), 25):
        batch = todo[start:start + 25]
        listing = [{"i": k, "titel": j["title"], "firma": j["company"], "ort": j["loc"], "land": j["country"]} for k, j in enumerate(batch)]
        prompt = f"""Du bist ein erfahrener Recruiter für Medizintechnik in Deutschland und Italien. Bewerte, wie gut jede Stelle zum Kandidaten passt.

PROFIL:
{profile}

STELLEN (nur Titel, Firma, Ort, Land bekannt):
{json.dumps(listing, ensure_ascii=False)}

score 0-100 = Chance, dass die Bewerbung zu einem Gespräch führt und die Stelle dem Suchwunsch entspricht. Berücksichtige Rolle, Senioritätslevel, Fachgebiet, Entfernung zu Norddeutschland und nötige Sprachkenntnisse. Fachfremde Rollen höchstens 15.
why: was passt, höchstens 14 Wörter, Deutsch. gaps: wichtigste Lücke, höchstens 12 Wörter, Deutsch. Gib für jede Stelle genau ein Element mit ihrem i zurück."""
        try:
            resp = client.messages.parse(model=MODEL, max_tokens=8000,
                                         messages=[{"role": "user", "content": prompt}], output_format=Result)
            if resp.stop_reason != "end_turn" or resp.parsed_output is None:
                log("Claude: keine verwertbare Antwort", resp.stop_reason)
                continue
            for it in resp.parsed_output.items:
                if 0 <= it.i < len(batch):
                    batch[it.i].update(score=max(0, min(100, it.score)), why=it.why[:200], gaps=it.gaps[:200], scored_by="Claude")
        except Exception as e:  # noqa: BLE001 - fall back to keywords for this batch
            log("Claude-Bewertung fehlgeschlagen:", type(e).__name__, str(e)[:200])


# ---------------------------------------------------------------- Ablauf
def main():
    status, jobs = [], []
    if os.environ.get("ADZUNA_APP_ID") and os.environ.get("ADZUNA_APP_KEY"):
        jobs += fetch_adzuna(status)
    if os.environ.get("ANTHROPIC_API_KEY"):
        import anthropic
        client = anthropic.Anthropic()
        firms = CONFIG["companies"]
        for i in range(0, len(firms), 4):
            jobs += discover(client, firms[i:i + 4], status)
    if not status:
        sys.exit("Keine Quelle eingerichtet: Secrets ADZUNA_APP_ID und ADZUNA_APP_KEY anlegen (kostenlos, developer.adzuna.com).")

    old = {}
    if OUT.exists():
        try:
            for j in json.loads(OUT.read_text(encoding="utf-8")).get("jobs", []):
                old[j["key"]] = j
        except Exception:  # noqa: BLE001
            pass

    uniq = {}
    today = date.today().isoformat()
    for j in jobs:
        j["key"] = norm(j["company"]) + "|" + norm(j["title"]) + "|" + norm(j["loc"])
        if j["key"] in uniq:
            continue
        o = old.get(j["key"], {})
        j["first_seen"] = o.get("first_seen", today)
        for f in ("score", "why", "gaps", "scored_by"):
            if f in o:
                j[f] = o[f]
        j["last_seen"] = today
        uniq[j["key"]] = j
    # Die Websuche findet nicht jedes Mal dieselben Anzeigen: frühere Treffer 21 Tage behalten.
    cutoff = date.fromordinal(date.today().toordinal() - 21).isoformat()
    for k, o in old.items():
        if k not in uniq and o.get("last_seen", o.get("first_seen", "")) >= cutoff:
            uniq[k] = o
    jobs = list(uniq.values())[: CONFIG["max_jobs"]]

    pf = ROOT / "profile.md"
    profile = os.environ.get("PROFILE") or (pf.read_text(encoding="utf-8") if pf.exists() else "")
    todo = [j for j in jobs if j.get("scored_by") != "Claude"]
    if todo and profile and os.environ.get("ANTHROPIC_API_KEY"):
        score_with_claude(todo, profile)
    for j in jobs:
        if "score" not in j:
            sc, why, gaps = kw_score(j)
            j.update(score=sc, why=why, gaps=gaps, scored_by="Stichwort")
        j.pop("desc", None)

    jobs.sort(key=lambda j: -j["score"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "sources": status, "jobs": jobs}, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"{len(jobs)} Stellen gespeichert, {sum(1 for j in jobs if j['scored_by'] == 'Claude')} von Claude bewertet")


if __name__ == "__main__":
    main()
