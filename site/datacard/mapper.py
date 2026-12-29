"""InvenioRDM record (API JSON) -> Genesis data card v2.0.0.

Pure Python (needs only PyYAML), so it can be tested without an Invenio instance.

Produces the card as a dict (YAML front matter) plus a Markdown narrative.
A capability section is emitted only when every required field can be filled
from the record; otherwise supports_<x> is "No" and the missing fields are
listed in `gaps`.

Inputs beyond the standard record:
  custom_fields["rai:*"]  AI-Readiness fields (Croissant RAI 1.0)
  columns                 optional [(name, data_type)] from Croissant record sets
"""
import datetime
import html
import re
import unicodedata

import yaml

TEMPLATE_VERSION = "2.0.0"

PRODUCT_TYPES = {
    "dataset": "Dataset", "software": "Computer_Related", "model": "Model",
    "publication-article": "Journal_Article", "publication-report": "Technical_Report",
    "publication-thesis": "Thesis/Dissertation", "publication-book": "Book",
}
LANG3TO2 = {"eng": "en", "deu": "de", "fra": "fr", "spa": "es", "por": "pt", "zho": "zh"}
SPDX = {"cc-by-4.0": "CC-BY-4.0", "cc0-1.0": "CC0-1.0", "cc-by-sa-4.0": "CC-BY-SA-4.0",
        "cc-by-nc-4.0": "CC-BY-NC-4.0", "mit": "MIT", "apache-2.0": "Apache-2.0"}
RELATIONS = {  # DataCite relation id -> schema RelationshipTypeEnum
    "iscitedby": "is_cited_by", "cites": "cites", "issupplementto": "is_supplement_to",
    "issupplementedby": "is_supplemented_by", "describes": "describes",
    "isdescribedby": "is_described_by", "isversionof": "is_version_of",
    "hasversion": "has_version", "ispartof": "is_part_of", "haspart": "has_part",
    "references": "references", "isreferencedby": "is_referenced_by",
    "isdocumentedby": "is_documented_by", "documents": "documents",
    "isderivedfrom": "is_derived_from", "issourceof": "is_source_of",
    "ispublishedin": "is_published_in", "isreviewedby": "is_reviewed_by",
    "reviews": "reviews", "isidenticalto": "is_identical_to",
    "ispreviousversionof": "is_previous_version_of", "continues": "continues",
}
ID_TYPES = {"doi": "doi", "handle": "handle", "ark": "ark", "purl": "purl",
            "url": "url", "urn": "urn"}
TABULAR = {"csv", "tsv", "parquet", "xlsx", "xls"}


def _text(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def _snake(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:60].strip("_") or "dataset"


def _date(s):
    return (s or datetime.date.today().isoformat())[:10]


def _ident(pid_scheme, value):
    t = ID_TYPES.get(pid_scheme)
    return {"type": t, "value": value} if t else {"type": "other", "value": value}


def _semver(v):
    """Schema wants N.N[.N]; Invenio versions are free text such as "v1"."""
    m = re.search(r"\d+(\.\d+){0,2}", v or "")
    if not m:
        return "1.0.0"
    parts = m.group(0).split(".")
    return ".".join(parts + ["0"] * (2 - len(parts))) if len(parts) < 2 else m.group(0)


OPEN_LICENSE_PREFIXES = ("cc-", "cc0", "mit", "apache", "odc-")
VALIDATION_HEADING = re.compile(r"validation|quality|verification", re.I)
AI_CONDITIONS = "Use within the stated intended use cases and limitations."
RESTRICTED_NOTE = "Files are restricted. Access is granted through the repository."
GOV_COMMENT = ("Derived automatically from repository metadata. Export control, DMP and OSTI "
               "status are not recorded in this repository.")


def _validation_section(methods_html):
    """Text of the Methods section whose heading mentions validation/quality/verification."""
    parts = re.split(r"(<h[1-6][^>]*>.*?</h[1-6]>)", methods_html or "", flags=re.I | re.S)
    for i, part in enumerate(parts):
        if re.match(r"<h[1-6]", part, re.I) and VALIDATION_HEADING.search(_text(part)):
            body = parts[i + 1] if i + 1 < len(parts) else ""
            return _text(body) or None
    return None


def _no_pii(text):
    """True only when the statement's first sentence plainly says there is none.

    "None. ..." or "No personal ..." count; a qualified answer such as
    "None of a sensitive nature" (which may still involve names) does not.
    """
    first = re.split(r"[.;:]", (text or "").strip(), maxsplit=1)[0].strip().lower()
    return first in ("none", "no", "not applicable", "n/a") or first.startswith(("no personal", "no pii"))


def _product_type(rt):
    return "Dataset" if rt.startswith("dataset") else PRODUCT_TYPES.get(rt, "Other")


def _person(poo, affiliations=None):
    if poo.get("type") == "organizational" or not poo.get("family_name"):
        org = {"name": poo.get("name") or "Unknown"}
        for i in poo.get("identifiers") or []:
            if i.get("scheme") == "ror":
                org["ror_id"] = "https://ror.org/" + i["identifier"]
        return {"organization": org}
    p = {"given_name": poo.get("given_name") or "-", "family_name": poo["family_name"]}
    for i in poo.get("identifiers") or []:
        if i.get("scheme") == "orcid":
            p["orcid"] = "https://orcid.org/" + i["identifier"]
    if affiliations:
        a = affiliations[0]
        p["affiliation"] = {"name": a.get("name") or a.get("id")}
        if a.get("id"):
            p["affiliation"]["ror_id"] = "https://ror.org/" + a["id"]
    return {"person": p}


def map_record(rec, columns=None, base_url="https://repository.example.org",
               restricted_note=RESTRICTED_NOTE, repository_name=None):
    """Return (card, gaps, rai) for a serialized record dict."""
    md = rec.get("metadata", {})
    cf = rec.get("custom_fields") or {}
    rai = {k[4:]: _text(v) for k, v in cf.items() if k.startswith("rai:") and v}
    access = rec.get("access") or {}
    rid = rec.get("id", "unknown")
    landing = f"{base_url}/records/{rid}"
    title = md.get("title") or "Untitled"
    gaps = {}
    public = access.get("record") == "public" and access.get("files", "public") == "public"
    now = _date(rec.get("updated"))
    repo_name = repository_name or md.get("publisher") or "InvenioRDM"

    # ---- sensitivity (no Invenio field yet: assumed for an unclassified repository)
    sens = {"overall_sensitivity": "Public" if public else "Unclassified_Uncontrolled",
            "source_marking_string": "not_applicable", "source_marking_scheme": "None",
            "classified_status": "No", "cui_status": "No", "ucni_status": "No"}

    doi = (rec.get("pids") or {}).get("doi", {}).get("identifier")
    primary = {"type": "doi", "value": doi} if doi else {"type": "url", "value": landing}

    creators = md.get("creators") or []
    authors = [_person(c.get("person_or_org", {}), c.get("affiliations")) for c in creators]
    contributors = [_person(c.get("person_or_org", {}), c.get("affiliations"))
                    for c in md.get("contributors") or []]
    orgs, seen = [], set()
    for c in creators + (md.get("contributors") or []):
        for a in c.get("affiliations") or []:
            key = a.get("id") or a.get("name")
            if key and key not in seen:
                seen.add(key)
                o = {"name": a.get("name") or key}
                if a.get("id"):
                    o["ror_id"] = "https://ror.org/" + a["id"]
                orgs.append(o)
    if not orgs:
        orgs = [{"name": md.get("publisher") or "Unknown"}]
        gaps.setdefault("discoverability", []).append(
            "research_organizations (no creator affiliations; publisher used)")
    sponsors = []
    for f in md.get("funding") or []:
        s = {"name": (f.get("funder") or {}).get("name") or (f.get("funder") or {}).get("id")}
        if (f.get("funder") or {}).get("id"):
            s["ror_id"] = "https://ror.org/" + f["funder"]["id"]
        aw = f.get("award") or {}
        if aw.get("number"):
            s["award_number"] = aw["number"]
        if aw.get("title"):
            s["program"] = (aw["title"].get("en") if isinstance(aw["title"], dict) else aw["title"])
        sponsors.append(s)
    if not sponsors:
        sponsors = [{"name": "not_applicable"}]
        gaps.setdefault("discoverability", []).append("sponsor_organizations (no funding in record)")
    project = next((s.get("program") for s in sponsors if s.get("program")), None)
    if not project:
        project = "not_applicable"
        gaps.setdefault("discoverability", []).append("identification.project (no award title)")

    methods = next((_text(d["description"]) for d in md.get("additional_descriptions") or []
                    if (d.get("type") or {}).get("id") == "methods"), None)
    desc = {"dataset_summary": _text(md.get("description")) or title,
            "keywords": [s["subject"] for s in md.get("subjects") or [] if s.get("subject")] or ["not_applicable"]}
    if rai.get("dataUseCases"):
        desc["purpose"] = rai["dataUseCases"]
    if methods or rai.get("dataCollection"):
        desc["collection_methodology"] = methods or rai["dataCollection"]
    if rai.get("dataLimitations"):
        desc["limitations"] = rai["dataLimitations"]

    first = creators[0].get("person_or_org", {}) if creators else {}
    contact = _person(first, creators[0].get("affiliations") if creators else None)
    langs = [LANG3TO2.get(l.get("id"), l.get("id")) for l in md.get("languages") or []]
    filename = f"genesis_datacard_{_snake(title)}.md"

    disc = {
        "datacard": {
            "template_version": TEMPLATE_VERSION, "datacard_version": "1.0.0",
            "filename": filename, "language": "en",
            "id": {"type": "url", "value": f"{landing}/export/genesis-datacard"},
            "sensitivity": dict(sens), "creation_method": "Automated",
            "created_date": _date(rec.get("created") or rec.get("updated")),
            "updated_date": now,
            "change_log": [{"change_date": now, "datacard_version": "1.0.0",
                            "summary": "Generated from the InvenioRDM record metadata."}],
            "created_by": [{"contribution_date": now,
                            "description": "Generated automatically by the repository's data card export.",
                            "creator": {"organization": {"name": repo_name,
                                                         "role": ["Distributor"]}}}],
        },
        "identification": {"name": title, "project": project,
                           "version": _semver(md.get("version")), "primary_id": primary},
        "dataset_description": desc,
        "product_type": _product_type((md.get("resource_type") or {}).get("id", "")),
        "release_status": "Published" if rec.get("is_published", True) else "Draft",
        "contact": [contact],
        "authors": authors or [{"organization": {"name": md.get("publisher") or "Unknown"}}],
        "sponsor_organizations": sponsors,
        "research_organizations": orgs,
        "sensitivity": dict(sens),
        "workflow": {"state": "Published" if rec.get("is_published", True) else "Review"},
    }
    if md.get("publisher"):
        disc["dataset_publisher"] = {"name": md["publisher"]}
    if contributors:
        disc["contributors"] = contributors
    if (access.get("embargo") or {}).get("until"):
        disc["workflow"]["embargo_until"] = access["embargo"]["until"]

    card = {"xCard": {"card_type": "dataset"}, "discoverability": disc}

    # ---- accessibility: always derivable
    files = (rec.get("files") or {}).get("entries") or {}
    level = "Open" if public else "Restricted"
    pol = {"access_level": level}
    if not public:
        pol["authorization_required"] = ["Account"]
        pol["access_restrictions"] = restricted_note
    acc = {"access_policy": pol,
           "access": {"current_location": f"{landing}/files", "publicly_facing_landing_page_url": landing,
                      "intended_repositories": [{"name": repo_name,
                                                 "access_level": level, "is_primary": "Yes",
                                                 "date_deposited": _date(md.get("publication_date"))}]}}
    total = sum(f.get("size") or 0 for f in files.values())
    if total:
        acc["dataset_scale"] = {"compressed_bytes": total}
    card["accessibility"] = acc

    # ---- interoperability
    exts = sorted({k.rsplit(".", 1)[-1].lower() for k in files if "." in k}) or \
        [f.split("/")[-1] for f in md.get("formats") or []]
    ds = {"formats": exts or ["unknown"],
          "modalities": ["tabular"] if TABULAR & set(exts) else ["other"]}
    if langs:
        ds["language"] = langs[0]
    if columns:
        ds["features"] = [{"name": n, "data_type": t} for n, t in columns]
    prov = {}
    if rai.get("dataCollection") or methods:
        prov["was_generated_by"] = rai.get("dataCollection") or methods
    if rai.get("dataPreprocessingProtocol"):
        prov["processing_steps"] = rai["dataPreprocessingProtocol"]
    missing = [n for n, ok in [("data_structure.features (no column info)", columns),
                               ("provenance.was_generated_by (AI-Readiness 'Data collection' or a Methods description)", prov.get("was_generated_by")),
                               ("provenance.processing_steps (AI-Readiness 'Preprocessing')", prov.get("processing_steps"))] if not ok]
    related = {"datasets": [], "publications": []}
    for r in md.get("related_identifiers") or []:
        rel = RELATIONS.get(((r.get("relation_type") or {}).get("id") or "").lower())
        if not rel:
            continue
        ident = _ident(r.get("scheme"), r.get("identifier"))
        if (r.get("resource_type") or {}).get("id", "").startswith("dataset"):
            related["datasets"].append({"name": r.get("identifier"), "identifier": ident, "relationship": rel})
        else:
            related["publications"].append(dict(ident, relationship=rel))
    related = {k: v for k, v in related.items() if v}
    dates = {"issued": _date(md.get("publication_date")), "modified": now}
    for d in md.get("dates") or []:
        if (d.get("type") or {}).get("id") == "collected" and "/" in d.get("date", ""):
            a, b = d["date"].split("/", 1)
            if len(a) == 10:
                dates["data_collection_start"] = a
            if len(b) == 10:
                dates["data_collection_end"] = b
    if not missing:
        interop = {"data_structure": ds, "provenance": prov, "dates": dates}
        if related:
            interop["related_resources"] = related
        card["interoperability"] = interop
    else:
        gaps["interoperability"] = missing

    # ---- reusability
    dq = {}
    if rai.get("dataCollectionMissingData"):
        dq["completeness"] = rai["dataCollectionMissingData"]
    if rai.get("dataLimitations"):
        dq["known_issues"] = rai["dataLimitations"]
    methods_html = next((d.get("description") for d in md.get("additional_descriptions") or []
                         if (d.get("type") or {}).get("id") == "methods"), None)
    validation = _validation_section(methods_html) or rai.get("dataAnnotationAnalysis")
    if validation:
        dq["validation_methods"] = validation
    missing = [n for n, ok in [("data_quality.completeness (AI-Readiness 'Missing data')", dq.get("completeness")),
                               ("data_quality.known_issues (AI-Readiness 'Limitations')", dq.get("known_issues")),
                               ("data_quality.validation_methods (a 'Validation' section in the Methods description, "
                                "or AI-Readiness 'Annotation analysis')", dq.get("validation_methods"))] if not ok]
    reus_extra = {}
    rights = md.get("rights") or []
    if rights:
        r0 = rights[0]
        spdx = SPDX.get(r0.get("id"))
        lic = {"spdx_id": spdx or "Other",
               "name": (r0.get("title") or {}).get("en") if isinstance(r0.get("title"), dict) else (r0.get("title") or r0.get("id") or "Other")}
        if r0.get("link") or (r0.get("props") or {}).get("url"):
            lic["url"] = r0.get("link") or r0["props"]["url"]
        reus_extra["license"] = lic
    year = (md.get("publication_date") or now)[:4]
    cit = {"author": "; ".join((c.get("person_or_org") or {}).get("name") or
                               f"{(c.get('person_or_org') or {}).get('family_name', '')}, {(c.get('person_or_org') or {}).get('given_name', '')}"
                               for c in creators) or "Unknown",
           "title": title, "year": year, "url": landing}
    if md.get("publisher"):
        cit["publisher"] = md["publisher"]
    if doi:
        cit["doi"] = doi
    reus_extra["citation"] = {"preferred_citation": cit}
    if len(files) == 1:
        (f,) = files.values()
        algo, _, val = (f.get("checksum") or ":").partition(":")
        integ = {"checksum_available": "Yes", "checksum_type": algo, "checksum_value": val}
    elif files:
        sums = [(k, *(f.get("checksum") or ":").partition(":")[::2]) for k, f in sorted(files.items())]
        algos = {a for _, a, _ in sums}
        if len(algos) == 1 and all(v for _, _, v in sums):
            integ = {"checksum_available": "Yes", "checksum_type": algos.pop(),
                     "checksum_value": "; ".join(f"{k}: {v}" for k, _, v in sums),
                     "fixity_policy": "Per-file checksums are listed on the record's files endpoint."}
        else:
            integ = {"checksum_available": "No",
                     "fixity_policy": "Per-file checksums are listed on the record's files endpoint."}
    else:
        integ = {"checksum_available": "No"}
    if not missing:
        card["reusability"] = dict(reus_extra, data_quality=dq, integrity=integ)
    else:
        gaps["reusability"] = missing

    # ---- governed use: derived from AI-Readiness text + access/licence; unknown facts stay "Unknown"
    notes = []
    pii_no = _no_pii(rai.get("personalSensitiveInformation"))
    if rai.get("personalSensitiveInformation") and rai.get("dataUseCases"):
        pii = "No" if pii_no else "Pending_Review"
        lic_id = ((md.get("rights") or [{}])[0].get("id") or "").lower()
        open_release = public and lic_id.startswith(OPEN_LICENSE_PREFIXES)
        use_gov = {"current_use": f"Published in the {repository_name or re.sub(r'^https?://', '', base_url) or 'InvenioRDM'} repository ({level.lower()} access)",
                   "intended_use": rai["dataUseCases"]}
        if rai.get("dataLimitations"):
            use_gov["out_of_scope_use"] = rai["dataLimitations"]
        rr = {"agreement_required": "No" if open_release else "Yes",
              "public_release_status": "Approved" if public else "Pending",
              "record_status": "Unknown"}
        if open_release:
            rr["ip_restriction_type"] = "None"
        else:
            rr["agreement_type"] = ["LICENSE"] if lic_id else ["OTHER"]
        card["governed_use"] = {
            "use_governance": use_gov,
            "non_sensitivity_governance_metadata": {
                "export_control": {"export_control_status": "Unknown", "foreign_national_access_status": "Unknown"},
                "privacy": {"privacy_status": pii, "pii_status": pii, "phi_status": pii,
                            "privacy_regime_notes": rai["personalSensitiveInformation"]},
                "rights_release_records": rr,
            },
            "compliance": {"doe_data_management_plan": "Unknown", "osti_elink2_metadata_compliant": "Unknown",
                           "irb_approved": "not_applicable" if pii == "No" else "Unknown"},
        }
        notes += [GOV_COMMENT,
                  "Unknown in this card: export control status, foreign national access, record status "
                  "(federal/contractor), DOE data management plan, OSTI E-Link 2 compliance"
                  + ("." if pii == "No" else ", IRB approval.")]
        if pii != "No":
            notes.append("Privacy, PII and PHI status are 'Pending_Review': the record's 'Personal and sensitive "
                         "information' statement does not say that there is none.")
    else:
        gaps["governed_use"] = [n for n, k in [
            ("privacy (AI-Readiness 'Personal and sensitive information')", "personalSensitiveInformation"),
            ("use_governance.intended_use (AI-Readiness 'Intended use cases')", "dataUseCases")] if not rai.get(k)]

    # ---- AI usability
    if rai.get("dataUseCases") and rai.get("dataBiases") and rai.get("dataSocialImpact"):
        restr = rai["dataUseCases"] + (" Limitations: " + rai["dataLimitations"] if rai.get("dataLimitations") else "")
        usage = {}
        for kind in ("training", "inference", "evaluation"):
            if public:
                usage[f"{kind}_use_status"] = "Conditional"
                usage[f"{kind}_use_conditions"] = AI_CONDITIONS
            else:
                usage[f"{kind}_use_status"] = "No"
        usage.update({"restrictions": restr, "bias_risks": rai["dataBiases"],
                      "safety_considerations": rai["dataSocialImpact"],
                      "human_review_required": "No" if (pii_no and public) else "Yes"})
        card["ai_usability"] = {"ai_usage": usage}
    else:
        gaps["ai_usability"] = [n for n, k in [
            ("restrictions (AI-Readiness 'Intended use cases')", "dataUseCases"),
            ("bias_risks (AI-Readiness 'Known biases')", "dataBiases"),
            ("safety_considerations (AI-Readiness 'Social impact')", "dataSocialImpact")] if not rai.get(k)]

    flags = {"supports_discoverability": "Yes"}
    for sec in ["accessibility", "interoperability", "reusability", "governed_use", "ai_usability"]:
        flags[f"supports_{sec}"] = "Yes" if sec in card else "No"
    out = {"xCard": card.pop("xCard")}
    out.update(flags)
    out.update(card)
    if notes:
        gaps["_notes"] = notes  # narrative only, never part of the YAML card
    return out, gaps, rai


def _yesno(card, sec):
    return "Yes" if card.get(f"supports_{sec}") == "Yes" else "No"


def to_markdown(card, gaps, rai):
    d = card["discoverability"]
    i = d["identification"]
    gaps = dict(gaps)
    notes = gaps.pop("_notes", [])
    L = ["---", yaml.safe_dump(card, sort_keys=False, allow_unicode=True, width=100).rstrip(), "---", ""]
    L += [f"# Datacard for {i['name']}", "",
          "### Machine Usability Snapshot", "",
          "| Capability | Supported |", "|---|---|"]
    for sec, label in [("discoverability", "Discoverability"), ("accessibility", "Accessibility"),
                       ("interoperability", "Interoperability"), ("reusability", "Reusability"),
                       ("governed_use", "Governed use"), ("ai_usability", "AI usability")]:
        L.append(f"| {label} | {_yesno(card, sec)} |")
    L += ["", "# ---- Discoverable ----", "", "## Description", "", "### Dataset Description", "",
          d["dataset_description"]["dataset_summary"], ""]
    if d["dataset_description"].get("purpose"):
        L += ["### Domain and Purpose", "", d["dataset_description"]["purpose"], ""]
    L += ["### Keywords", "", ", ".join(d["dataset_description"]["keywords"]), "",
          "## Sensitivity", "", f"Overall sensitivity: {d['sensitivity']['overall_sensitivity']}. "
          "Not classified, not CUI, not UCNI.", "",
          "## Context and Provenance", "", "### Developed by", ""]
    for a in d["authors"]:
        p = a.get("person")
        if p:
            line = f"- {p['given_name']} {p['family_name']}"
            if p.get("orcid"):
                line += f" ({p['orcid']})"
            if p.get("affiliation"):
                line += f", {p['affiliation']['name']}"
        else:
            line = f"- {a['organization']['name']}"
        L.append(line)
    L += ["", "### Funding", ""] + [f"- {s['name']}" + (f", award {s['award_number']}" if s.get("award_number") else "")
                                    for s in d["sponsor_organizations"]] + [""]
    if d["dataset_description"].get("collection_methodology"):
        L += ["## Methods", "", "### Dataset generation, collection, and procedures", "",
              d["dataset_description"]["collection_methodology"], ""]
    a = card.get("accessibility")
    if a:
        L += ["# ---- Accessible ----", "", "## Sharing & Access", "",
              f"Access level: {a['access_policy']['access_level']}. "
              + a["access_policy"].get("access_restrictions", ""), "",
              f"Landing page: {a['access']['publicly_facing_landing_page_url']}", ""]
    io = card.get("interoperability")
    if io:
        ds = io["data_structure"]
        L += ["# ---- Interoperable ----", "", "## Data Structure", "", "### Files & Structure", "",
              f"Formats: {', '.join(ds['formats'])}. Modalities: {', '.join(ds['modalities'])}.", ""]
        if ds.get("features"):
            L += ["### Variables", "", "| Name | Type |", "|---|---|"] + \
                 [f"| {f['name']} | {f.get('data_type', '')} |" for f in ds["features"]] + [""]
        L += ["### Data Processing", "", io["provenance"]["processing_steps"], ""]
    r = card.get("reusability")
    if r:
        L += ["# ---- Reusable ----", ""]
        if r.get("license"):
            L += ["## License and Usage Rights", "", r["license"].get("name") or r["license"]["spdx_id"], ""]
        L += ["### Data Quality & Limitations", "", r["data_quality"]["completeness"], "",
              r["data_quality"]["known_issues"], ""]
        if r["data_quality"].get("validation_methods"):
            L += ["### Validation", "", r["data_quality"]["validation_methods"], ""]
    g = card.get("governed_use")
    if g:
        ug = g["use_governance"]
        nsg = g["non_sensitivity_governance_metadata"]
        L += ["# ---- Governed Use ----", "", "## Use Governance", "", f"Current use: {ug['current_use']}.", ""]
        if ug.get("intended_use"):
            L += ["### Intended use", "", ug["intended_use"], ""]
        if ug.get("out_of_scope_use"):
            L += ["### Out of scope", "", ug["out_of_scope_use"], ""]
        pr, rr = nsg["privacy"], nsg["rights_release_records"]
        L += ["## Privacy, Rights and Release", "",
              f"PII: {pr['pii_status']}. PHI: {pr.get('phi_status', 'Unknown')}. "
              f"Export control: {nsg['export_control']['export_control_status']}. "
              f"Agreement required: {rr['agreement_required']}. Public release: {rr['public_release_status']}.", ""]
        if pr.get("privacy_regime_notes"):
            L += [pr["privacy_regime_notes"], ""]
    ai = (card.get("ai_usability") or {}).get("ai_usage")
    if ai:
        L += ["# ---- AI Usability ----", "", "## AI Usage", "",
              f"Training: {ai['training_use_status']}. Inference: {ai['inference_use_status']}. "
              f"Evaluation: {ai['evaluation_use_status']}. Human review required: {ai['human_review_required']}.", ""]
        if ai.get("training_use_conditions"):
            L += [f"Conditions: {ai['training_use_conditions']}", ""]
        L += ["### Restrictions", "", ai["restrictions"], "", "### Known biases", "", ai["bias_risks"], "",
              "### Safety and social impact", "", ai["safety_considerations"], ""]
    elif rai.get("dataBiases") or rai.get("dataSocialImpact"):
        L += ["# ---- AI Usability (narrative only) ----", ""]
        if rai.get("dataBiases"):
            L += ["### Known biases", "", rai["dataBiases"], ""]
        if rai.get("dataSocialImpact"):
            L += ["### Safety and social impact", "", rai["dataSocialImpact"], ""]
    if notes:
        L += ["---", "", "_Notes:_", ""] + [f"- {n}" for n in notes] + [""]
    open_gaps = {k: v for k, v in gaps.items() if v}
    if open_gaps:
        L += ["---", "", "_Not yet supported by this card (missing in the repository record):_", ""]
        for k, v in open_gaps.items():
            L.append(f"- **{k}**: " + "; ".join(v))
        L.append("")
    return "\n".join(L)
