"""FAIR² (fair2.ai) export for InvenioRDM v14.

FAIR² is a Croissant document with extra, FAIR²-specific properties, so this
serializer starts from the Croissant export (the sibling croissant package, which
already brings files, record sets and Responsible AI fields) and adds:

- the FAIR² JSON-LD context (vendored, v1.7.4) and dct:conformsTo value,
- metadataVersion / metadataModified,
- dataArticle (from related identifiers),
- methodSection, built from the "Methods" additional descriptions,
- qualifiedAttribution with CRO / CRediT roles for creators and contributors,
- fair2:access / fair2:embargo / accessRights, from the record's access
  settings (and, optionally, a custom field marking signed-in-only records),
- prov:wasDerivedFrom, from "Is derived from" related identifiers.

Spec: https://github.com/fair-squared/fair2-spec (CC BY 4.0).
"""

import copy
import re
from html.parser import HTMLParser

from flask import current_app
from flask_resources import MarshmallowSerializer
from flask_resources.serializers import JSONSerializer
from idutils import to_url
from invenio_rdm_records.resources.serializers.schemaorg.schema import (
    PersonOrOrgSchema,
)

from ..croissant import CroissantSchema
from .context import CONTEXT

FAIR2_SPEC_VERSION = "1.7.4"
FAIR2_PROFILE = f"https://fair2.ai/spec/v{FAIR2_SPEC_VERSION}"

# Related identifier relation types that point at a paper describing the data,
# in order of preference.
ARTICLE_RELATIONS = ("isdescribedby", "isdocumentedby", "issupplementto")

CRO = "http://purl.obolibrary.org/obo/CRO_"
CREDIT = "http://purl.org/credit/ontology#CREDIT_"
AUTHOR_ROLE = CRO + "0000001"

# InvenioRDM creator/contributor role id -> CRO / CRediT role IRIs.
ROLE_IRIS = {
    "datacollector": [CRO + "0000036", CREDIT + "00000005"],  # data collection / Investigation
    "datacurator": [CRO + "0000027", CREDIT + "00000002"],  # curator / Data curation
    "datamanager": [CRO + "0000015"],  # data role
    "editor": [CREDIT + "00000014"],  # Writing - review & editing
    "projectleader": [CRO + "0000065", CREDIT + "00000007"],  # Project administration
    "projectmanager": [CRO + "0000065", CREDIT + "00000007"],
    "researcher": [CREDIT + "00000005"],  # Investigation
    "sponsor": [CRO + "0000097", CREDIT + "00000004"],  # Funding acquisition
    "supervisor": [CRO + "0000082", CREDIT + "00000010"],  # Supervision
    "workpackageleader": [CRO + "0000081"],  # coordination role
}

ROLE_LABELS = {
    CRO + "0000001": "author role",
    CRO + "0000015": "data role",
    CRO + "0000027": "curator role",
    CRO + "0000036": "data collection role",
    CRO + "0000065": "project management role",
    CRO + "0000081": "coordination role",
    CRO + "0000082": "supervisory role",
    CRO + "0000097": "funding source role",
    CREDIT + "00000002": "Data curation",
    CREDIT + "00000004": "Funding acquisition",
    CREDIT + "00000005": "Investigation",
    CREDIT + "00000007": "Project administration",
    CREDIT + "00000010": "Supervision",
    CREDIT + "00000014": "Writing – review & editing",
}

TIERS = {
    "L0": ("L0 — Open", "No authentication is required. The data is distributed "
           "unencrypted; the licence and use terms apply, but do not gate access."),
    "L1": ("L1 — Registered", "An authenticated identity (login) and acceptance "
           "of the terms are required."),
    "L2": ("L2 — Credentialed", "Access is granted individually by the data owner."),
}


# --------------------------------------------------------------------------
# Methods: HTML additional descriptions -> sections and steps
# --------------------------------------------------------------------------

class _Blocks(HTMLParser):
    """Split rich-text HTML into blocks: ("h", text), ("p", text), ("li", text)."""

    HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
    BLOCKS = HEADINGS | {"p", "li", "div", "pre", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self._kind = None
        self._buf = []
        self._strong = []
        self._depth = 0

    def _flush(self):
        text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        if text:
            kind = self._kind or "p"
            # A paragraph that is entirely bold reads as a heading.
            strong = re.sub(r"\s+", " ", "".join(self._strong)).strip()
            if kind == "p" and strong and strong == text and len(text) < 150:
                kind = "h"
            self.blocks.append((kind, text))
        self._buf, self._strong, self._kind = [], [], None

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCKS:
            self._flush()
            self._kind = "h" if tag in self.HEADINGS else ("li" if tag == "li" else "p")
        elif tag == "br":
            self._buf.append(" ")
        elif tag in ("strong", "b"):
            self._depth += 1

    def handle_endtag(self, tag):
        if tag in self.BLOCKS:
            self._flush()
        elif tag in ("strong", "b"):
            self._depth = max(0, self._depth - 1)

    def handle_data(self, data):
        self._buf.append(data)
        if self._depth:
            self._strong.append(data)

    def close(self):
        super().close()
        self._flush()
        return self.blocks


def html_blocks(text):
    if "<" not in (text or ""):
        return [("p", p.strip()) for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    parser = _Blocks()
    parser.feed(text)
    return parser.close()


def method_steps(text):
    """Return [(name, description)] for one methods text.

    Headings start a new step (their text is the step name, the following
    paragraphs its description). Without headings, each list item or paragraph
    is a step named "Step n".
    """
    blocks = html_blocks(text)
    if any(k == "h" for k, _t in blocks):
        steps, name, body = [], None, []
        for kind, t in blocks:
            if kind == "h":
                if name or body:
                    steps.append((name, " ".join(body)))
                name, body = t, []
            else:
                body.append(t)
        steps.append((name, " ".join(body)))
        steps = [(n or f"Step {i}", d or n) for i, (n, d) in enumerate(steps, 1)]
        return [(n, d) for n, d in steps if d]
    return [(f"Step {i}", t) for i, (_k, t) in enumerate(blocks, 1)]


def method_sections(obj):
    descs = [
        d for d in (obj.get("metadata") or {}).get("additional_descriptions") or []
        if (d.get("type") or {}).get("id") == "methods" and (d.get("description") or "").strip()
    ]
    sections = []
    for n, d in enumerate(descs, 1):
        steps = method_steps(d["description"])
        if not steps:
            continue
        sid = f"methods/{n}"
        plain = " ".join(t for _k, t in html_blocks(d["description"]))
        section = {
            "@id": sid,
            "@type": "Section",
            "name": "Methods" if len(descs) == 1 else f"Methods ({n})",
            "description": plain,
            "step": [],
        }
        for i, (name, desc) in enumerate(steps, 1):
            step = {"@id": f"{sid}/steps/{i}", "@type": "Step", "name": name, "description": desc}
            if i < len(steps):
                step["next"] = {"@id": f"{sid}/steps/{i + 1}"}
            section["step"].append(step)
        sections.append(section)
    for a, b in zip(sections, sections[1:]):
        a["next"] = {"@id": b["@id"]}
    return sections


# --------------------------------------------------------------------------
# People and roles
# --------------------------------------------------------------------------

def _people(entries, prefix):
    """Schema.org Person/Organization nodes, each with an IRI (ORCID/ROR or local)."""
    schema = PersonOrOrgSchema()
    nodes = []
    for i, entry in enumerate(entries or [], 1):
        node = schema.dump(entry)
        node.setdefault("@id", f"{prefix}/{i}")
        nodes.append(node)
    return nodes


def _roles(entry, is_creator):
    role = (entry.get("role") or {})
    rid = role.get("id")
    out = [{"@id": AUTHOR_ROLE}] if is_creator else []
    out += [{"@id": iri} for iri in ROLE_IRIS.get(rid, [])]
    if rid and rid not in ROLE_IRIS:
        title = (role.get("title") or {}).get("en") or rid
        out.append({"@type": "ContributorRole", "name": title})
    return out


def role_nodes(attrs):
    """Bodies of the role IRIs used, for the document's "included" block."""
    used = []
    for a in attrs:
        for r in a["hadRole"]:
            iri = r.get("@id")
            if iri and iri not in used:
                used.append(iri)
    return [{"@id": iri, "@type": "ContributorRole", "name": ROLE_LABELS[iri]} for iri in used]


def attributions(md, creators, contributors):
    result = []
    for entries, nodes, is_creator, kind in (
        (md.get("creators"), creators, True, "creators"),
        (md.get("contributors"), contributors, False, "contributors"),
    ):
        for i, (entry, node) in enumerate(zip(entries or [], nodes), 1):
            roles = _roles(entry, is_creator)
            if not roles:
                continue
            attr = {
                "@id": f"attributions/{kind}/{i}",
                "@type": "Attribution",
                "agent": node["@id"],
                "hadRole": roles,
            }
            if is_creator:
                attr["position"] = i
            result.append(attr)
    return result


# --------------------------------------------------------------------------
# Access
# --------------------------------------------------------------------------

def access_tier(obj):
    access = obj.get("access") or {}
    if access.get("files") == "public" and access.get("record") == "public":
        return "L0"
    # Optional: FAIR2_SIGNED_IN_FIELD = ("<custom field>", "<value>") marks
    # restricted records whose record and files every signed-in user may see.
    field, value = current_app.config.get("FAIR2_SIGNED_IN_FIELD") or (None, None)
    if field and (obj.get("custom_fields") or {}).get(field) == value:
        return "L1"
    return "L2"


def governance(obj):
    tier = access_tier(obj)
    out = {"fair2:access": {"tier": tier}}
    embargo = (obj.get("access") or {}).get("embargo") or {}
    if tier != "L0" and embargo.get("active") and embargo.get("until"):
        out["fair2:embargo"] = {"until": f'{embargo["until"]}T00:00:00Z'}
    name, definition = TIERS[tier]
    out["accessRights"] = {
        "@id": f"https://fair2.ai/ns/{tier}",
        "@type": "DefinedTerm",
        "name": name,
        "definition": definition,
        "url": f"https://fair2.ai/spec/v{FAIR2_SPEC_VERSION}/specification/governance/#access-tiers",
    }
    return out


# --------------------------------------------------------------------------
# Related identifiers
# --------------------------------------------------------------------------

def _related(md, relations):
    out = []
    for rel in md.get("related_identifiers") or []:
        if (rel.get("relation_type") or {}).get("id") in relations:
            url = to_url(rel.get("identifier", ""), rel.get("scheme", ""), "https")
            if url:
                out.append((rel["relation_type"]["id"], url))
    return out


# Resource types that are never the data article, e.g. a Genesis data card
# record linked with "Is described by".
NOT_ARTICLE_TYPES = ("datacard",)
_LOCAL_RECORD = re.compile(r"/records/([a-z0-9]{5}-[a-z0-9]{5})/?$")


def _local_resource_type(url):
    """Resource type id of the record on this site that url points at, else None.

    Only used to leave such records out of dataArticle; never raises.
    """
    try:
        from flask import current_app
        from invenio_access.permissions import system_identity
        from invenio_rdm_records.proxies import current_rdm_records_service

        base = (current_app.config.get("SITE_UI_URL") or "").rstrip("/")
        m = _LOCAL_RECORD.search(url or "")
        if not base or not m or not url.startswith(base + "/records/"):
            return None
        rec = current_rdm_records_service.read(system_identity, m.group(1)).to_dict()
        return ((rec.get("metadata") or {}).get("resource_type") or {}).get("id")
    except Exception:  # noqa: BLE001 - a lookup problem must not break the export
        return None


def _is_not_article(rel, url):
    if ((rel.get("resource_type") or {}).get("id") or "") in NOT_ARTICLE_TYPES:
        return True
    return _local_resource_type(url) in NOT_ARTICLE_TYPES


def data_article(md):
    found = []
    for rel in md.get("related_identifiers") or []:
        relation = (rel.get("relation_type") or {}).get("id")
        if relation in ARTICLE_RELATIONS:
            url = to_url(rel.get("identifier", ""), rel.get("scheme", ""), "https")
            if url and not _is_not_article(rel, url):
                found.append((relation, url))
    for relation in ARTICLE_RELATIONS:
        for rel, url in found:
            if rel == relation:
                return url
    return None


def describe_record_sets(record_sets, file_names):
    """FAIR² requires a description on every record set and field.

    Columns are detected automatically and carry no description of their own,
    so say what is known: where the column comes from and its detected type.
    """
    for rs in record_sets or []:
        files = sorted({
            file_names.get((f.get("source") or {}).get("fileObject", {}).get("@id"), "")
            for f in rs.get("field", [])
        } - {""})
        where = f"file {', '.join(files)}" if files else "the dataset files"
        rs.setdefault("description", f"Rows of {where}, with columns detected automatically.")
        for f in rs.get("field", []):
            dtype = str(f.get("dataType", "")).split(":")[-1] or "unknown"
            f.setdefault(
                "description",
                f'Column "{f.get("name")}" of {where} (detected type: {dtype}).',
            )


def _date(value):
    return value[:10] if isinstance(value, str) else value


# --------------------------------------------------------------------------
# Serializer
# --------------------------------------------------------------------------

class Fair2Schema(CroissantSchema):
    """FAIR² = Croissant + FAIR² vocabulary."""

    def dump(self, obj, *args, **kwargs):
        out = super().dump(obj, *args, **kwargs)
        md = obj.get("metadata") or {}
        landing = obj["links"]["self_html"]

        ctx = copy.deepcopy(CONTEXT)
        # Relative ids (files, methods, people without ORCID) resolve against
        # the record's landing page, as in the spec's reference example.
        ctx["@base"] = landing.rstrip("/") + "/"
        ctx.setdefault("@language", "en")  # mlcroissant needs it
        out["@context"] = ctx
        out["@type"] = "Dataset"

        ident = out.get("@id") or landing
        out["@id"] = ident
        out["identifier"] = ident
        out["url"] = landing

        conforms = out.get("conformsTo") or []
        if isinstance(conforms, str):
            conforms = [conforms]
        out["conformsTo"] = [*conforms, FAIR2_PROFILE]

        for key in ("dateCreated", "dateModified", "datePublished"):
            if key in out:
                out[key] = _date(out[key])
        out["metadataVersion"] = f"1.0.{obj.get('revision_id') or 0}"
        out["metadataModified"] = _date(obj.get("updated"))
        if not out.get("version"):
            out["version"] = md.get("version") or "1.0.0"
        if "keywords" not in out:
            out["keywords"] = [md.get("resource_type", {}).get("id", "dataset")]

        # FileObjects: FAIR² context names the class without a prefix.
        for f in out.get("distribution", []):
            if f.get("@type") == "cr:FileObject":
                f["@type"] = "FileObject"
            f["contentSize"] = str(f.get("contentSize", "")).replace(" B", "") or "0"

        describe_record_sets(
            out.get("recordSet"),
            {f["@id"]: f.get("name") for f in out.get("distribution", [])},
        )

        creators = _people(md.get("creators"), "creators")
        contributors = _people(md.get("contributors"), "contributors")
        out["creator"] = creators
        if contributors:
            out["contributor"] = contributors
        attrs = attributions(md, creators, contributors)
        if attrs:
            out["qualifiedAttribution"] = attrs
            out["included"] = role_nodes(attrs)

        article = data_article(md)
        if article:
            out["dataArticle"] = article
        # This record is the data archive, but dataArchive must not point back
        # at the document's own @id: mlcroissant fails on self-references
        # (FAIR² Croissant compatibility rule 3).

        derived = [url for _r, url in _related(md, ("isderivedfrom",))]
        if derived:
            out["wasDerivedFrom"] = [{"@id": u} for u in derived]

        sections = method_sections(obj)
        if sections:
            out["methodSection"] = sections

        out.update(governance(obj))
        out.pop("measurementTechnique", None)  # now in methodSection
        return out


class Fair2Serializer(MarshmallowSerializer):
    def __init__(self, **options):
        super().__init__(
            format_serializer_cls=JSONSerializer,
            object_schema_cls=Fair2Schema,
            list_schema_cls=None,
            schema_kwargs={"context": {}},
            **options,
        )
