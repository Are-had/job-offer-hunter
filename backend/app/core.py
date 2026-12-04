"""core.py - what the routes share: the settings, your API keys, the scan's progress and the helpers that turn the
engine's rows (jobfinder/) into JSON. The data (database, CVs, letters) is in data/, or in JOBFINDER_DATA_DIR when set."""
from __future__ import annotations

import atexit
import json
import re
import sys
import threading
from datetime import datetime
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # the repository: jobfinder/, frontend/, api_keys.txt, assets/, static/
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jobfinder import llm, market  # noqa: E402
from jobfinder.analysis import analyze_pipeline  # noqa: E402
from jobfinder.classify import (EXPERIENCES, KIND_GROUPS, KIND_LABEL, OFFER_TYPES, WORK_TIMES, contract_type, fr_regions,  # noqa: E402
                                experience_years, regions_of, wanted_types, work_time)
from jobfinder.config import (APPLICANT_DEFAULT, CONFIG_DEFAULT, PRESET_DAYS, PROFILE_DEFAULT,  # noqa: E402
                              run_profile, upgrade_config, upgrade_profile)
from jobfinder.scan import Progress, run_scan  # noqa: E402
from jobfinder.store import (FOLDER_SETTINGS, GlobalSession, Job, SessionLocal, Source, active_folder,  # noqa: E402
                             clear_results, folders, get_setting, init_db, keep_recent_offers, keyword_sources,
                             load_keys, open_folder, scan_ended, scan_running_elsewhere, set_setting, unfinished_scan)
from jobfinder.web import offer_link  # noqa: E402

init_db()

PRESETS = list(PRESET_DAYS) + ["All dates"]
SEARCH_MODES = {"cv": "Search by my CV", "keywords": "Search by keywords"}
STATUS_LABEL = {"relevant": "Relevant", "review": "To check", "candidate": "Not analysed", "new": "Not analysed",
                "excluded": "Excluded", "dismissed": "Removed", "out_of_range": "Out of the date range"}
TYPE_LABEL = {"cdi": "CDI", "cdd": "CDD", "phd": "PhD", "postdoc": "Post-doc", "internship": "Internship",
              "apprenticeship": "Apprenticeship", "student": "Student job", "other": "Other job",
              "job": "Job (CDI / CDD not stated)",
              "phd_postdoc": "PhD / post-doc"}
READ_OUTCOME = {"offers_found": "offers found", "nothing_in_range": "read: nothing in the date range",
                "no_offers_detected": "no offers detected", "partial": "possibly incomplete",
                "no_openings": "read: the website says it has no offers now"}
PROVIDER_LABEL = {"ollama": "Ollama (local, free)", "openrouter": "OpenRouter", "xai": "xAI (Grok)", "cohere": "Cohere",
                  "nvidia": "NVIDIA NIM", "gemini": "Gemini", "groq": "Groq", "openai": "OpenAI", "anthropic": "Anthropic"}


# --------------------------------------------------------------------------- settings and keys
def load_settings() -> tuple[dict, dict, dict]:
    """(config, profile, applicant) as saved, upgraded when an older version saved them. The config (AI model, date
    range, AI switches) is shared by every search folder; the profile and your details are the active folder's."""
    with GlobalSession() as g:
        cfg = get_setting(g, "config", CONFIG_DEFAULT)
        cfg = {**cfg, "providers": {**CONFIG_DEFAULT["providers"], **(cfg.get("providers") or {})}}
        cfg, changed = upgrade_config(cfg)
        if changed:
            set_setting(g, "config", cfg)
    with SessionLocal() as s:
        prof = get_setting(s, "profile", PROFILE_DEFAULT)
        ap = get_setting(s, "applicant", APPLICANT_DEFAULT)
        prof, changed = upgrade_profile(prof)
        if changed:
            set_setting(s, "profile", prof)
    return cfg, prof, ap


def save_setting(name: str, value: dict):
    """A folder's own settings in its database, the shared ones in the main database."""
    with (SessionLocal() if name in FOLDER_SETTINGS else GlobalSession()) as s:
        set_setting(s, name, value)


def folder_name(fid: str | None = None) -> str:
    fid = fid or active_folder()
    return next((f["name"] for f in folders() if f["id"] == fid), fid)


def own_keys() -> dict:
    """Your keys (api_keys.txt)."""
    return load_keys()


def scan_profile(prof: dict) -> dict:
    """The profile a scan works with: by your CV, or by your keywords."""
    return run_profile(prof)


# --------------------------------------------------------------------------- the scan (one at a time, in this process)
class Scanner:
    """The one scan of this process: started in a thread, followed through `prog` (the engine's Progress)."""

    def __init__(self):
        self.prog = Progress()
        self.thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return bool(self.prog.snap()[0]["running"]) or scan_running_elsewhere()

    def start(self, resume: dict | None = None, keep_results: bool = False) -> None:
        """keep_results: the new offers are added to this folder's results instead of replacing them."""
        cfg, prof, _ = load_settings()
        if resume:
            ids = resume["todo"]
            cfg = {**cfg, **resume.get("cfg", {})}
            prof = scan_profile(resume.get("profile") or prof)
        else:
            with SessionLocal() as s:
                if not keep_results:
                    clear_results(s)  # a new search replaces this folder's results (your marks stay)
                keyword_sources(s, cfg)  # Hellowork searched with the profile's keywords (when ticked)
                ids = [r.id for r in s.query(Source).all()]
            prof = scan_profile(prof)
        keys = own_keys()
        cfg, prof = json.loads(json.dumps(cfg)), json.loads(json.dumps(prof))
        # a search by keywords reads the offers without the AI unless it is turned on
        cfg["ai_analysis"] = not prof.get("keywords_only") or bool(cfg.get("ai_analysis_keywords"))
        cfg["_keys"] = keys if cfg.get("ai_readers", True) else None  # in memory only: lets the AI read hard websites
        self.thread = threading.Thread(
            target=run_scan, args=(ids, cfg, prof, self.prog, lambda pr, feed: analyze_pipeline(cfg, prof, keys, pr, feed)),
            kwargs={"resume": resume}, daemon=True, name="scan")
        self.thread.start()

    def stop(self) -> None:
        self.prog.cancel.set()


SCANNER = Scanner()


_TIMES: dict = {}  # (uid, content hash) -> 'Full-time' | 'Part-time' | 'not stated': the offer's text is read once


def time_label(j: Job) -> str:
    """'Full-time', 'Part-time' or 'not stated', as the offer states it (classify.work_time)."""
    key = (j.uid, j.content_hash, j.employment_type)
    if key not in _TIMES:
        _TIMES[key] = WORK_TIMES.get(work_time(j.employment_type, j.title, j.description), "not stated")
    return _TIMES[key]


_EXPS: dict = {}  # (uid, content hash) -> 'Beginner' | '3 years' | 'not stated'


def experience_label(j: Job) -> str:
    """The years of experience the offer asks for: 'Beginner', '1 year', '3 years' or 'not stated' (classify.experience_years)."""
    key = (j.uid, j.content_hash, j.title)
    if key not in _EXPS:
        n = experience_years(j.title, j.description)
        _EXPS[key] = "not stated" if n is None else "Beginner" if n == 0 else f"{n} year{'s' if n > 1 else ''}"
    return _EXPS[key]


def warm_regions():
    """The region of every place and the working time of every offer of the open folder, worked out once in the
    background: the Results page does not wait for them (a few seconds for thousands of offers)."""
    try:
        with SessionLocal() as s:
            for (loc,) in s.query(Job.location_original).distinct():
                region_names(loc)
            for j in s.query(Job).filter(Job.status.notin_(["out_of_range", "dismissed"])).yield_per(200):
                time_label(j)  # and the working time of each offer
                experience_label(j)  # and the years of experience it asks for
    except Exception:  # pragma: no cover - only a head start: the page works it out itself otherwise
        pass


def launch():
    """At start: the search folder used last is opened again, with its results (each folder keeps its results until a
    new search in it replaces them; a search that did not finish waits to be resumed)."""
    open_folder(active_folder())
    threading.Thread(target=warm_regions, daemon=True, name="regions").start()
    with SessionLocal() as s:
        market.run_if_due(s)  # the statistics, every 15 days

    def on_exit():
        if SCANNER.prog.snap()[0]["running"]:  # during a scan: it stays to be resumed, with every offer read so far
            with SessionLocal() as s:
                keep_recent_offers(s)
                scan_ended(s, "the app was closed during the scan")
    atexit.register(on_exit)


# --------------------------------------------------------------------------- offers as JSON
def web_link(u) -> str | None:
    """Only http(s) links are offered (a scraped 'javascript:' URL is never a link)."""
    return u if str(u or "").lower().startswith(("http://", "https://")) else None


def online_for(since) -> str:
    """'2026-10-12' -> '2026-10-12 (30 days)': how long the app has seen the offer online."""
    try:
        n = (datetime.now().date() - datetime.strptime(since, "%Y-%m-%d").date()).days
    except (TypeError, ValueError):
        return ""
    return f"{since} ({'today' if n <= 0 else '1 day' if n == 1 else f'{n} days'})"


def offer_type(j: Job) -> str:
    """The offer's exact type (cdi, cdd, phd, postdoc, internship, apprenticeship, other), else its broad kind (job,
    phd_postdoc), else '' (not stated): the AI's reading first, then the title's."""
    ti, r = (j.extra or {}).get("title_info") or {}, j.relevance_json or {}
    if r.get("contract_type"):
        return r["contract_type"]
    kind = r.get("contract_kind") if r.get("contract_kind") not in (None, "unknown") else (
        ti.get("training") or ("job" if ti.get("contract") in ("cdi", "cdd", "freelance", "interim", "vie") else ""))
    return contract_type(kind, j.title, j.employment_type) or kind or ""


def offer_row(j: Job, mark=None) -> dict:
    """One line of the results list."""
    ti, r = (j.extra or {}).get("title_info") or {}, j.relevance_json or {}
    link = web_link(offer_link(j.url, j.title, j.apply_url))
    return dict(uid=j.uid, title=j.title, company=j.employer or "", location=j.location_original or "",
                published=f"{j.pub_date:%Y-%m-%d}" if j.pub_date else "",
                online_since=online_for((j.extra or {}).get("first_seen")),
                type=TYPE_LABEL.get(offer_type(j), "not stated"), region=region_names(j.location_original or j.city),
                time=time_label(j), experience=experience_label(j),
                topics=", ".join(r.get("research_topics") or ti.get("topics", [])),
                relevance=j.relevance_score, match=j.match_score, link=link, status=j.status,
                applied=bool(mark and mark.state == "applied"), comment=(mark.note or "") if mark else "",
                not_checked=(j.reason or "").endswith("not checked by AI"),
                why=(j.reason or "")[:200] if j.status == "excluded" else "")  # why it was set aside


@lru_cache(maxsize=16384)
def region_names(location) -> str:
    """'Palaiseau (91)' -> 'Île-de-France'; '' when the place names no French region ('France', remote, abroad)."""
    names = fr_regions()
    return ", ".join(sorted(names[r] for r in regions_of(location or "") if r in names))


def meta() -> dict:
    """The fixed lists the pages show: offer types, date ranges, providers, labels."""
    cfg, _, _ = load_settings()
    return {"offer_types": OFFER_TYPES, "job_types": list(KIND_GROUPS["job"]), "presets": PRESETS,
            "search_modes": SEARCH_MODES, "providers": list(cfg["providers"]), "provider_labels": PROVIDER_LABEL,
            "paid_providers": sorted(llm.PAID), "type_labels": TYPE_LABEL, "kind_labels": KIND_LABEL,
            "status_labels": STATUS_LABEL, "regions": fr_regions(), "work_times": WORK_TIMES,
            "experiences": EXPERIENCES}


def wanted(prof: dict) -> list[str]:
    """The offer types a profile looks for, one by one (older profiles: 'job', 'phd_postdoc' expanded)."""
    return [k for k in OFFER_TYPES if k in wanted_types(prof)]


def models_caption(cfg: dict, prof: dict) -> dict:
    """What the next search will use: the first model, whether the AI is used at all, the hosted providers."""
    keys, p2 = own_keys(), scan_profile(prof)
    by_words = bool(p2.get("keywords_only"))
    ai_used = not by_words or bool(cfg.get("ai_analysis_keywords")) or bool(cfg.get("ai_readers", True))
    chain = llm.model_chain(cfg, keys)
    hosted = sorted({x[0] for x in chain if x[0] in llm.PAID}) if cfg.get("auto_models") else []
    return {"ai_used": ai_used, "by_keywords": by_words, "first": {"provider": chain[0][0], "model": chain[0][1]},
            "order": [f"{p} / {m}" + {"#2": " (second key)", "#3": " (third key)", "#4": " (fourth key)"}.get(k[len(p):], "")
                      for p, m, k in chain],
            "hosted": hosted, "keywords": p2.get("keywords") if by_words else []}


def clean_name(x: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", x)[:120]
