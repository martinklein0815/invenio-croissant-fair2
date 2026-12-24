"""Offline check of the FAIR² export against the FAIR² SHACL shapes.

Usage: SITE_PARENT=<dir containing your site package> FAIR2_SPEC=<clone of fair2-spec> \
       SITE_PACKAGE=<your site package name> python test_fair2.py
Needs: invenio-app-rdm 14 (or the instance venv), pyshacl.
"""
import importlib, json, glob, os, sys
from unittest import mock
sys.path.insert(0, os.environ.get("SITE_PARENT", "."))
import invenio_rdm_records.resources.serializers.schemaorg.schema as so
so.get_vocabulary_props = lambda *a, **k: {"schema.org": "https://schema.org/Dataset"}
Fair2Serializer = importlib.import_module(os.environ.get("SITE_PACKAGE", "my_site") + ".fair2").Fair2Serializer

BASE = "https://repository.example.org"
def record(**over):
    r = {
     "id": "abcd1-23456", "revision_id": 7, "created": "2026-12-24T10:00:00+00:00", "updated": "2026-12-24T18:00:00.123+00:00",
     "pids": {"doi": {"identifier": "10.99999/abcd1-23456", "provider": "external"}},
     "links": {"self": f"{BASE}/api/records/abcd1-23456", "self_html": f"{BASE}/records/abcd1-23456", "files": f"{BASE}/api/records/abcd1-23456/files"},
     "access": {"record": "public", "files": "public", "embargo": {"active": False}},
     "metadata": {"title": "Fictional soccer teams", "description": "<p>Fictional statistics for 120 teams.</p>",
      "publication_date": "2026-12-01", "version": "1.0.0", "publisher": "Example Repository",
      "resource_type": {"id": "dataset"},
      "creators": [
        {"person_or_org": {"type": "personal", "name": "Carberry, Josiah", "given_name": "Josiah", "family_name": "Carberry", "identifiers": [{"scheme": "orcid", "identifier": "0000-0002-1825-0097"}]}, "affiliations": [{"id": "05gq02987", "name": "Brown University", "identifiers":[{"scheme":"ror","identifier":"05gq02987"}]}]},
        {"person_or_org": {"type": "personal", "name": "Doe, Jane", "given_name": "Jane", "family_name": "Doe"}, "role": {"id": "datacurator", "title": {"en": "Data curator"}}}],
      "contributors": [{"person_or_org": {"type": "organizational", "name": "Example University Library"}, "role": {"id": "hostinginstitution", "title": {"en": "Hosting institution"}}}],
      "rights": [{"id": "cc-by-4.0", "link": "https://creativecommons.org/licenses/by/4.0/legalcode", "title": {"en": "CC BY 4.0"}}],
      "subjects": [{"subject": "sports"}],
      "dates": [{"date": "2026-01/2026-06", "type": {"id": "collected"}}],
      "additional_descriptions": [{"type": {"id": "methods"}, "description": "<h3>Generation</h3><p>Teams were generated with a random seed.</p><p><strong>Validation</strong></p><p>Values were range-checked.</p>"}],
      "related_identifiers": [
        {"identifier": "10.99999/article.1", "scheme": "doi", "relation_type": {"id": "isdescribedby"}},
        {"identifier": "10.99999/source.1", "scheme": "doi", "relation_type": {"id": "isderivedfrom"}}]},
     "custom_fields": {"rai:dataBiases": "Fictional; no real-world bias."},
     "files": {"enabled": True, "entries": {"fictional_soccer_teams.csv": {"key": "fictional_soccer_teams.csv", "size": 16073, "mimetype": "text/csv", "checksum": "md5:5d41402abc4b2a76b9719d911017c592"}}},
    }
    for k, v in over.items():
        cur = r
        *path, last = k.split(".")
        for p in path: cur = cur[p]
        cur[last] = v
    return r

def validate(doc):
    from pyshacl import validate as v
    from rdflib import Graph
    spec = os.environ.get("FAIR2_SPEC", "fair2-spec")
    data = Graph().parse(data=json.dumps(doc), format="json-ld")
    shapes = Graph()
    for f in glob.glob(f"{spec}/shapes/turtle/*.ttl"): shapes.parse(f, format="turtle")
    ont = Graph().parse(f"{spec}/ontologies/fair2_ontology.ttl", format="turtle")
    ok, _g, text = v(data, shacl_graph=shapes, ont_graph=ont, inference="rdfs")
    msgs = [l.strip() for l in text.splitlines() if l.strip().startswith(("Severity", "Message", "Result Path", "Focus"))]
    return ok, msgs

if __name__ == "__main__":
    from flask import Flask
    app = Flask("t")
    app.config["FAIR2_SIGNED_IN_FIELD"] = ("visibility_level", "all")
    with app.app_context():
        s = Fair2Serializer()
        cases = {
          "full": record(),
          "no_article": record(**{"metadata.related_identifiers": []}),
          "no_doi_restricted_embargo": record(**{"pids": {}, "access": {"record": "public", "files": "restricted", "embargo": {"active": True, "until": "2027-06-01"}}}),
          "signed_in_only": record(**{"access": {"record": "restricted", "files": "restricted", "embargo": {"active": False}}, "custom_fields": {"visibility_level": "all"}}),
          "plain_methods": record(**{"metadata.additional_descriptions": [{"type": {"id": "methods"}, "description": "First we did A.\n\nThen B."}]}),
        }
        for name, rec in cases.items():
            doc = json.loads(s.serialize_object(rec))
            json.dump(doc, open(f"{name}.fair2.json", "w"), indent=1, ensure_ascii=False)
            ok, msgs = validate(doc)
            print(f"== {name}: conforms={ok} tier={doc['fair2:access']} article={doc.get('dataArticle')}")
            for m in msgs[:16]: print("   ", m)
