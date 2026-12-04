"""Offline tests: bilingual title analysis (classic job titles and research-subject titles)."""
import pytest

from jobfinder.classify import analyze_title, classify_location, clean_title, expand_keywords, location_from_text
from jobfinder.config import PROFILE_DEFAULT

P = PROFILE_DEFAULT


@pytest.mark.parametrize("raw, clean", [
    ("Ingénieur Machine Learning H/F", "Ingénieur Machine Learning"),
    ("Senior Data Scientist (m/w/d)", "Senior Data Scientist"),
    ("2026-460 - Ingénieur Analyse de Cycle de Vie Produits H/F", "Ingénieur Analyse de Cycle de Vie Produits"),
    ("Machine Learning Engineer (REQ2026082281)", "Machine Learning Engineer"),
    ("Ingénieur(e) systèmes embarqués F/H", "Ingénieur systèmes embarqués"),
    ("Développeur·se Python - F/H/X", "Développeur Python"),
    ("Consultant Data / IA (F/H)", "Consultant Data / IA"),
])
def test_clean_title(raw, clean):
    assert clean_title(raw) == clean


@pytest.mark.parametrize("title, verdict, kind", [
    ("Apprentissage profond pour la détection d'anomalies dans les séries temporelles", "pass", "research_topic"),
    ("Robust speech recognition in noisy environments", "pass", "research_topic"),
    ("Vision par ordinateur et deep learning pour la robotique agricole", "pass", "research_topic"),
    ("Ingénieur de recherche – Méthodes bayésiennes pour la localisation de sources", "pass", "job"),
    ("Ingénieur Machine Learning H/F", "pass", "job"),
    ("Architecte Solution Data & IA", "pass", "job"),
    ("Chef de projet IA", "maybe", "job"),                  # management role on an AI topic: the AI decides
    ("Ingénieur systèmes embarqués F/H", "maybe", "job"),   # technical, topic unknown: the AI decides
    ("Méthodes d'optimisation stochastique pour réseaux électriques", "maybe", "research_topic"),
    ("Conseiller de vente en magasin", "reject", "job"),
    ("Sales Advisor", "reject", "job"),
    ("Stage - Ingénieur IA", "reject", "job"),
    ("Thèse : reconstruction 3D à partir d'images satellite", "reject", "research_topic"),
    ("Post-doctorant en vision par ordinateur", "reject", "research_topic"),
])
def test_analyze_title(title, verdict, kind):
    i = analyze_title(title, "", P)
    assert (i.verdict, i.kind) == (verdict, kind), i


def test_offer_types():
    on = {**P, "offer_types": ["job", "phd_postdoc"]}
    assert analyze_title("Thèse : reconstruction 3D à partir d'images satellite", "", on).verdict == "pass"
    assert analyze_title("Postdoc in speech enhancement", "", on).verdict == "pass"
    assert analyze_title("Stage - Ingénieur IA", "", on).verdict == "reject"
    stages = {**P, "offer_types": ["internship"]}
    assert analyze_title("Stage - Ingénieur IA", "", stages).verdict == "pass"
    assert analyze_title("[Stage M2] – Image Reconstruction for Structured Illumination", "", stages).verdict == "pass"
    assert analyze_title("Alternance Data Scientist", "", stages).verdict == "reject"
    assert analyze_title("Alternance Data Scientist", "", {**P, "offer_types": ["apprenticeship"]}).verdict == "pass"
    assert analyze_title("CDI Ingénieur Machine Learning", "", stages).verdict == "reject"
    # lab pages often omit the word 'stage': the AI checks the contract in the description
    assert analyze_title("Agents autonomes et systèmes multi-agents pour la robotique", "", stages).verdict == "maybe"
    assert analyze_title("Ingénieur IA", "", {**P, "include_phd_postdoc": True}).verdict == "pass"  # older saved profile


def test_mixed_employment_tags_do_not_make_a_job_an_internship():
    # Hellowork tagged a Thales signal-processing engineer's job "['INTERN', 'FULL_TIME']" (15 Nov 2026): it was dropped as
    # an internship before the AI read it. Tags naming a training kind and a regular job leave it to the title and the text.
    jobs = {**P, "offer_types": ["job"]}
    i = analyze_title("Ingénieur en Traitement du Signal et Pistage", "", jobs, "['INTERN', 'FULL_TIME']")
    assert (i.verdict, i.training, i.contract) == ("pass", "", ""), i
    assert analyze_title("Data Engineer", "", jobs, "['PART_TIME', 'APPRENTICESHIP']").verdict != "reject"
    # the title still tells an internship, and tags that name only one kind still decide
    assert analyze_title("Stage - Ingénieur IA", "", jobs, "['INTERN', 'FULL_TIME']").verdict == "reject"
    assert analyze_title("Ingénieur IA", "", jobs, "INTERN").verdict == "reject"
    assert analyze_title("Ingénieur IA", "", jobs, "Internship (stage)").verdict == "reject"
    assert analyze_title("Ingénieur IA", "", jobs, "graduate intern").verdict == "reject"
    assert analyze_title("Ingénieur IA", "", jobs, "Full-time, permanent (CDI)").contract == "cdi"
    stages = {**P, "offer_types": ["internship"]}
    assert analyze_title("Ingénieur IA", "", stages, "INTERN").verdict == "pass"


def test_bilingual_topics_and_keywords():
    assert analyze_title("Ingénieur traitement du signal radar", "", P).topics == ["signal processing"]
    assert "computer vision" in analyze_title("Computer Vision Engineer", "", P).topics
    assert "vision par ordinateur" in expand_keywords(["computer vision"])
    assert analyze_title("Ingénieur vision par ordinateur", "", {**P, "keywords": ["computer vision"]}).verdict == "pass"
    assert analyze_title("Data Scientist", "", P).lang == "en" and analyze_title("Ingénieur données", "", P).lang == "fr"


def test_location_from_text_and_french_codes():
    assert location_from_text("Type de contrat : CDI | Localisation : Rueil-Malmaison (92) | Salaire : 50k") == "Rueil-Malmaison (92)"
    assert classify_location("Rueil-Malmaison (92)")["france_eligible"]
    assert classify_location("FR-33-Merignac")["france_eligible"] and classify_location("FR-33-Merignac")["city"] == "Merignac"
    assert classify_location("Geneva, Switzerland")["location_verified"] and not classify_location("Geneva")["france_eligible"]
    assert classify_location("Casablanca, Maroc")["location_verified"] and not classify_location("Casablanca, Maroc")["france_eligible"]


def test_startup_business_roles_with_an_ai_word_are_not_research_offers():
    from jobfinder.classify import analyze_title
    from jobfinder.config import PROFILE_DEFAULT
    p = {**PROFILE_DEFAULT, "offer_types": ["job", "internship", "apprenticeship", "phd_postdoc"]}
    for t in ("SDR / chargé de prospection - Campus Paris", "Bras droit du CEO (F/H) - Stage 6 mois - Legaltech IA",
              "Founders Associate Intern (Product) [January 2027]", "PMO IA / Chief of Staff",
              "Freelance Product Designer — Human review interfaces for AI agents", "STAGE - UX/UI Designer"):
        assert analyze_title(t, "", p, "").verdict == "reject", t
    for t in ("Ingénieur SDR radio logicielle", "Stage - Traitement du signal SDR pour la 5G",  # Software-Defined Radio
              "AI Engineer - Stage - Janvier 2027", "Machine Learning & Computer Vision Platform Engineer"):
        assert analyze_title(t, "", p, "").verdict == "pass", t
    assert analyze_title("Ingénieur Cyber Sécurité Manager (CSM)", "", p, "").verdict != "reject"


def test_a_remote_offer_keeps_its_city():
    # Hellowork marks telework offers remote: 'Paris, Île-de-France, FR' still counts in the statistics' cities
    loc = classify_location("Paris, Île-de-France, FR", remote_hint=True)
    assert loc["france_eligible"] and loc["remote_status"] == "remote" and loc["city"] == "Paris"
    assert classify_location("Remote - France")["city"] is None and classify_location("Télétravail, France")["city"] is None


def test_a_wanted_role_with_an_excluded_word_goes_to_the_ai():
    """'Marketing Data Scientist Consultant' was rejected for 'marketing' although 'data scientist' is a profile keyword."""
    from jobfinder.classify import title_filter
    from jobfinder.config import PROFILE_DEFAULT
    assert title_filter("Marketing Data Scientist Consultant", "", PROFILE_DEFAULT)[0] == "maybe"
    assert title_filter("Chef de projet marketing", "", PROFILE_DEFAULT)[0] == "reject"
    assert title_filter("Responsable marketing digital", "", PROFILE_DEFAULT)[0] == "reject"


def test_a_location_field_stops_at_the_next_field_of_the_page():
    """Médiane / Akkodis pages write their fields without a colon: the location ran into the next ones."""
    from jobfinder.classify import clean_location
    assert clean_location("Palaiseau Avantages 40-45k€ Ingénieur développement et Validation") == "Palaiseau"
    assert clean_location("Firenze Niveau d'études minimum requis : 6. Bac +5 / Master") == "Firenze"
    assert clean_location("Personal protective equipment will be provided for site activities What will you") == ""
    assert clean_location("Paris, Île-de-France, France") == "Paris, Île-de-France, France"
    assert clean_location("Bruxelles ; Île-de-France") == "Bruxelles ; Île-de-France"
    assert clean_location("Annecy – 3 jours présentiel / 2 jours Télétravail") == "Annecy"


def test_a_list_of_cities_with_a_french_one_is_open_in_france():
    """Joko 'Paris, Barcelona' (18 offers), Helsing 'Munich - Berlin - London - Paris', Gradium 'Paris, San Francisco' were
    excluded as abroad: the comma was read as 'city, region'."""
    from jobfinder.classify import classify_location as c
    for loc in ("Paris, Barcelona", "Munich - Berlin - London - Paris", "Paris, San Francisco",
                "Paris, Berlin, Amsterdam, Brussels, Madrid, Zurich"):
        r = c(loc)
        assert r["france_eligible"] and r["city"] == "Paris", loc
    for loc in ("Woluwe-Saint-Pierre, Belgium", "Paris, Texas, USA", "Paris, TX", "Barcelona, Spain", "Berlin, Munich",
                "Chalfont St Giles, Buckinghamshire, United Kingdom"):
        assert not c(loc)["france_eligible"], loc
    assert c("Paris, Île-de-France, France")["city"] == "Paris"


def test_a_data_scientist_in_a_business_team_goes_to_the_ai():
    from jobfinder.classify import title_filter
    from jobfinder.config import PROFILE_DEFAULT
    assert title_filter("Data Scientist Finance - Contrôle de gestion - Freelance", "", PROFILE_DEFAULT)[0] == "maybe"
    assert title_filter("Contrôleur de gestion", "", PROFILE_DEFAULT)[0] == "reject"
    assert title_filter("Sales Specialist Data & IA", "", PROFILE_DEFAULT)[0] == "reject"
    assert title_filter("Account Executive IA", "", PROFILE_DEFAULT)[0] == "reject"


def test_a_cnrs_location_stops_before_its_contract_fields():
    from jobfinder.classify import clean_location
    assert clean_location("45071 ORLEANS Durée du contrat 3 mois Date d'Embauche 19/01/2027") == "45071 ORLEANS"


def test_an_offer_placed_abroad_that_can_be_held_in_france_is_found():
    """Qonto (listed in Milan), Alan (Belgium), Spendesk (Barcelona) say in their text that the job can be held in France."""
    from jobfinder.classify import france_among_places as f
    assert f("Location: You can choose to work in Qonto as long as you're living in (or willing to relocate to) either "
             "Germany, France, Italy, Serbia, or Spain.")
    assert f("- Location: You must be legally eligible to work from Belgium or France.")
    assert f("This role is based in Paris or in Barcelona. Fluency in French.")
    assert f("Offre disponible : Bruxelles Rennes")  is not None
    for text in ("Much of our Engineering organization is based in Paris, all work communication happens in English.",
                 "join a Legal team of four based in France and Italy.",
                 "an industrial environment in multinational team (France, Poland, India)",
                 "Agile environments Nice to Have Experience with Rust",
                 "our offices in Paris, London, New York and Singapore"):
        assert not f(text), text


def test_each_contract_type_is_chosen_alone():
    """The user's request (27 Nov 2026): CDI, CDD, PhD, post-doc, internship, apprenticeship, each one picked on its own."""
    from jobfinder.classify import contract_type, type_wanted, wanted_types
    assert wanted_types({"offer_types": ["job", "phd_postdoc"]}) == {"cdi", "cdd", "other", "phd", "postdoc"}  # older profiles
    cdi = {**P, "offer_types": ["cdi"]}
    assert analyze_title("CDI Ingénieur Machine Learning", "", cdi).verdict == "pass"
    assert analyze_title("CDD Ingénieur Machine Learning 12 mois", "", cdi).verdict == "reject"
    assert analyze_title("Ingénieur Machine Learning", "", cdi).verdict == "pass"  # contract not stated: kept
    assert analyze_title("Postdoc in speech enhancement", "", cdi).verdict == "reject"
    phd = {**P, "offer_types": ["phd"]}
    assert analyze_title("PhD position in deep learning for lidar", "", phd).verdict == "pass"
    assert analyze_title("Postdoc in speech enhancement", "", phd).verdict == "reject"
    assert analyze_title("Postdoc in speech enhancement", "", {**P, "offer_types": ["postdoc"]}).verdict == "pass"
    assert contract_type("phd_postdoc", "Post-doc", "CDD 24 mois") == "postdoc"  # a post-doc is a CDD too: still a post-doc
    assert contract_type("job", "Ingénieur", "Full-time, permanent (CDI)") == "cdi" and contract_type("job", "Ingénieur") == ""
    assert type_wanted("job", "", {"cdd"}) and not type_wanted("job", "cdi", {"cdd"}) and type_wanted("unknown", "", {"phd"})


def test_search_by_keywords_uses_the_keywords_alone():
    from jobfinder.config import run_profile
    kw = run_profile({**P, "search_mode": "keywords", "my_keywords": ["comptable", " business developer "]})
    assert kw["keywords"] == ["comptable", "business developer"] and kw["keywords_only"]
    assert run_profile(kw) == kw and run_profile(P) is P  # applied twice: the same; a search by CV: the profile itself
    assert analyze_title("Comptable fournisseurs H/F", "", kw).verdict == "pass"  # excluded by the research profile, wanted here
    assert analyze_title("Business Developer IA", "", kw).verdict == "pass"
    assert analyze_title("Data Scientist", "", kw).verdict == "reject"  # none of the keywords


def test_the_region_of_a_place_for_the_location_filter():
    """The user's request (30 Nov 2026): search in Île-de-France only, or in all of France."""
    from jobfinder.classify import fr_regions, outside_regions, regions_of
    idf = {"11"}
    for loc in ("Palaiseau (91)", "91120 Palaiseau", "GIF SUR YVETTE", "Île-de-France", "Paris, France", "Saint-Denis",
                "Plateau de Saclay", "Paris La Défense", "Rueil-Malmaison (92)", "Montigny-le-Bretonneux"):
        assert regions_of(loc) == idf, loc
    assert regions_of("FR-33-Merignac") == {"75"} and regions_of("Sophia Antipolis") == {"93"}
    assert regions_of("Lyon & Paris") == {"84", "11"} and regions_of("Ajaccio") == {"94"}
    assert regions_of("Saint-Paul-lez-Durance") == regions_of("Cadarache") == {"93"}
    for loc in ("France", "Remote - France", "London, UK", "2 sites", ""):  # no French region named
        assert regions_of(loc) == frozenset(), loc
    assert fr_regions()["11"] == "Île-de-France" and len(fr_regions()) == 18
    assert outside_regions("Toulouse", ["11"]) == "Toulouse is in Occitanie, not in Île-de-France"
    assert outside_regions("Massy", ["11"]) == "" and outside_regions("Toulouse", []) == ""  # [] = all of France
    assert outside_regions("France", ["11"]) == ""  # no region named: kept
    assert outside_regions("Lyon", ["11"], "remote") == ""  # fully remote, open to France: kept
    assert outside_regions("Lyon & Paris", ["11"]) == ""  # one of its places is in the region


def test_a_search_in_one_region_sets_the_others_aside():
    from datetime import datetime
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from jobfinder import store
    from jobfinder.config import CONFIG_DEFAULT, PROFILE_DEFAULT, run_config
    from jobfinder.scan import apply_filters
    engine = create_engine("sqlite://")
    store.Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as s:
        src = store.Source(url="https://x.fr/", label="X")
        s.add(src)
        s.flush()
        for uid, loc in (("a", "Palaiseau (91)"), ("b", "Toulouse"), ("c", "France")):
            s.add(store.Job(uid=uid, source_id=src.id, title="Data Scientist", url=f"https://x.fr/{uid}", status="new",
                            location_original=loc, pub_date=datetime.utcnow(), date_conf=0.95, date_source="json-ld"))
        s.commit()
        apply_filters(s, run_config({**CONFIG_DEFAULT, "date_preset": "Last 30 days"}), {**PROFILE_DEFAULT, "regions": ["11"]})
        got = {j.uid: (j.status, j.reason) for j in s.query(store.Job)}
    assert got["a"][0] == "candidate" and got["c"][0] in ("candidate", "review")
    assert got["b"] == ("excluded", "location: Toulouse is in Occitanie, not in Île-de-France")


def test_a_student_job_is_not_an_internship():
    """30 Nov 2026: a student-job search lost 'Hôte de Caisse Etudiant Vacances de Noel' as 'internships not wanted'."""
    from jobfinder.config import run_profile
    student = run_profile({**P, "offer_types": ["student", "cdd"], "search_mode": "keywords",
                           "my_keywords": ["hôte de caisse", "employé polyvalent"]})
    for t in ("Hôte de Caisse Etudiant Vacances de Noel", "Job étudiant - Employé polyvalent"):
        i = analyze_title(t, "", student)
        assert (i.verdict, i.training) == ("pass", "student"), (t, i)
    assert analyze_title("Hôte de caisse", "", student, "Job étudiant").training == "student"  # the website's own tag
    assert analyze_title("Stage - Hôte de caisse", "", student).verdict == "reject"  # an internship stays one
    assert analyze_title("Hôte de Caisse Etudiant", "", {**student, "offer_types": ["cdi"]}).verdict == "reject"


def test_full_or_part_time_as_the_offer_states_it():
    """30 Nov 2026: the user wants to search full-time or part-time offers."""
    from jobfinder.classify import outside_work_time, work_time
    assert work_time("FULL_TIME", "Data Scientist") == "full" and work_time("['PART_TIME']", "Vendeur") == "part"
    assert work_time("", "Employé polyvalent - Temps partiel") == "part"
    assert work_time("", "Hôte de caisse", "Contrat CDD, 24h par semaine, week-end.") == "part"
    assert work_time("", "Ingénieur", "Poste à temps plein, 35 heures hebdomadaires") == "full"
    assert work_time("", "Serveur", "Temps plein ou partiel selon vos disponibilités") == ""  # both: kept either way
    assert work_time("Temps plein", "Équipier", "temps partiel possible") == "full"  # the website's type first
    assert work_time("", "Data Analyst", "Rejoignez notre équipe") == ""  # not stated
    assert outside_work_time("part", "FULL_TIME", "Data Scientist") == "full-time offer, you look for part-time"
    assert outside_work_time("part", "", "Data Analyst", "") == "" and outside_work_time("", "FULL_TIME", "x") == ""


def test_the_words_and_companies_a_search_skips():
    """1 Dec 2026: 'baby sitter', 'ménage' or a company: skipped at once, without being added to the list."""
    from jobfinder.classify import skipped
    p = {"skip_words": ["baby sitter", "ménage"], "skip_companies": ["Acadomia"]}
    for title in ("Baby-sitter H/F à Paris", "Babysitter week-end", "Baby Sitters recherchés", "Agent de MÉNAGE"):
        assert skipped(title, "X", p).startswith("word"), title
    assert skipped("Déménageur", "Demeco", p) == ""  # a whole word only
    assert skipped("Professeur particulier", "ACADOMIA Paris 15", p) == "company 'Acadomia'"
    assert skipped("Hôte de caisse", "Carrefour", p) == "" and skipped("Baby sitter", "X", {}) == ""


def test_a_skipped_offer_is_set_aside_when_the_website_is_read():
    from datetime import datetime
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from jobfinder import store
    from jobfinder.config import CONFIG_DEFAULT, PROFILE_DEFAULT, run_config
    from jobfinder.scan import apply_filters
    engine = create_engine("sqlite://")
    store.Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as s:
        src = store.Source(url="https://x.fr/", label="X")
        s.add(src)
        s.flush()
        for uid, title, emp in (("a", "Baby-sitter du soir", "Yoopies"), ("b", "Data Scientist", "Acadomia"),
                                ("c", "Data Scientist", "Thales")):
            s.add(store.Job(uid=uid, source_id=src.id, title=title, employer=emp, url=f"https://x.fr/{uid}", status="new",
                            location_original="Paris", pub_date=datetime.utcnow(), date_conf=0.95, date_source="json-ld"))
        s.commit()
        apply_filters(s, run_config(CONFIG_DEFAULT), {**PROFILE_DEFAULT, "skip_words": ["baby sitter"],
                                                      "skip_companies": ["acadomia"]})
        got = {j.uid: (j.status, j.reason) for j in s.query(store.Job)}
    assert got["a"] == ("excluded", "skipped: word 'baby sitter' in the title")
    assert got["b"] == ("excluded", "skipped: company 'acadomia'") and got["c"][0] == "candidate"


def test_the_years_of_experience_an_offer_asks_for():
    from jobfinder.classify import experience_years as years, outside_experience
    for text, n in (("Vous avez 3 ans d'expérience minimum", 3), ("Expérience exigée de 3 An(s)", 3), ("Expérience : 2 ans", 2),
                    ("Vous justifiez de 3 à 5 ans d'expérience en data", 3), ("5+ years of professional experience", 5),
                    ("at least 4 years of experience", 4), ("Bac+5, deux ans d'expérience", 2),
                    ("minimum 2 years in a similar role", 2), ("Expérience professionnelle de 1 an", 1),
                    ("au moins deux à trois années d'expérience", 2), ("candidates with 2/3 years experience in AI", 2),
                    ("Débutant accepté", 0), ("une première expérience est un plus", 0)):
        assert years("Ingénieur", text) == n, text
    # a company's history, months, a degree's years and nothing said are not asked years
    for text in ("Fort de 30 ans d'expérience, notre cabinet recrute", "Fort de 10 ans d'expérience, notre cabinet recrute",
                 "stage de 6 mois, 2 ans de master", "CDI, 35h, Paris"):
        assert years("Ingénieur", text) is None, text
    assert years("Data Engineer Senior", "") == 3 and years("Data Engineer Junior", "") == 0
    assert years("Data Engineer Junior", "au moins 5 ans d'expérience") == 5  # the number asked wins
    assert outside_experience("2", "Dev", "5 ans d'expérience") == "asks for 5+ years, you look for up to 2 years"
    assert outside_experience("2", "Dev", "2 ans d'expérience") == outside_experience("", "Dev", "9 ans d'expérience") == ""
    assert outside_experience("0", "Dev", "Rien") == ""


def test_the_job_websites_own_experience_field_and_numbers_beat_beginner_words():
    """4 Dec 2026: offers from the user's results that were missed."""
    from jobfinder.classify import experience_years as years
    for text, n in (("Paris 1er - 75 CDI 40 000 - 60 000 € / an Services aux Entreprises Exp. 10 ans min. Lire dans l'app", 10),
                    ("Démarrage : Immédiat Expérience requise : A partir de 5 ans Contexte", 5),
                    ("Expérience : > 5 ans", 5), ("Expérience : < 6 mois", 0), ("CDI Exp. - 1 an", 0),
                    ("Profil recherché Au moins 5 ans sur des projets IA et/ou formation", 5),
                    ("Requirements Must have 8+ years of professional software engineering.", 8),
                    ("Nous recrutons aussi des jeunes diplômés. A minima 7 ans d'expérience en ingénierie data", 7),
                    ("une première expérience significative. Au moins 4 ans d'expérience dans la data", 4),
                    ("Vous disposez d'une expérience d'au moins de deux ans dans le domaine", 2)):
        assert years("Data Scientist", text) == n, text
    for text in ("Durée attendue sur le poste : 3 ans", "Le Conseil départemental est élu pour 6 ans",
                 "Great Place To Work France et Europe pendant 4 ans", "Avec plus de 100 ans d'expérience dans la santé"):
        assert years("Data Scientist", text) is None, text


def test_the_experience_shown_in_the_page_header_is_kept_with_a_json_ld_offer():
    """4 Dec 2026: Hellowork shows 'Exp. 5 à 10 ans' in the header; its JSON-LD text does not say it (and says 12 months)."""
    from jobfinder.adapters import _parse_detail
    from jobfinder.classify import experience_years
    html = """<html><head><script type="application/ld+json">{"@type": "JobPosting", "title": "Data Scientist",
      "description": "Pose deux fois la même question à ChatGPT.", "datePosted": "2026-12-02",
      "experienceRequirements": {"monthsOfExperience": 12}}</script></head>
      <body><ul><li>CDI</li><li>Bac +5</li><li>Exp. 5 à 10 ans</li></ul><p>Pose deux fois la même question.</p></body></html>"""
    job = _parse_detail(html, "https://www.hellowork.com/fr-fr/emplois/1.html")
    assert job["description"].startswith("Exp. 5 à 10 ans. ") and experience_years(job["title"], job["description"]) == 5
    for shown, n in (("Exp. 0 - 3 ans (débutants acceptés)", 0), ("Exp. 1 à 7 ans", 1), ("Exp. 5 ans", 5),
                     ("Expérience : 5 ans minimum", 5)):
        assert experience_years("Data Scientist", shown) == n, shown
