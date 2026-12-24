"""Croissant 1.1 serializer for InvenioRDM v14 (invenio-rdm-records 32.x).

Reuses the built-in schema.org JSON-LD serializer for the descriptive metadata and
rewrites the result into a Croissant document: Croissant @context, dct:conformsTo,
cr:FileObject per file (with md5 + size, which InvenioRDM already stores) and,
when available, cr:RecordSet entries describing the columns of tabular files.
"""

from urllib.parse import quote

from flask_resources import MarshmallowSerializer
from flask_resources.serializers import JSONSerializer
from invenio_rdm_records.resources.serializers.schemaorg.schema import SchemaorgSchema

from .rai import RAI_PROFILE, rai_properties
from .recordsets import record_sets

CROISSANT_PROFILE = "http://mlcommons.org/croissant/1.1"

CROISSANT_CONTEXT = {
    "@language": "en",
    "@vocab": "https://schema.org/",
    "citeAs": "cr:citeAs",
    "column": "cr:column",
    "conformsTo": "dct:conformsTo",
    "cr": "http://mlcommons.org/croissant/",
    "rai": "http://mlcommons.org/croissant/RAI/",
    "data": {"@id": "cr:data", "@type": "@json"},
    "equivalentProperty": "cr:equivalentProperty",
    "samplingRate": "cr:samplingRate",
    "dataType": {"@id": "cr:dataType", "@type": "@vocab"},
    "dct": "http://purl.org/dc/terms/",
    "examples": {"@id": "cr:examples", "@type": "@json"},
    "extract": "cr:extract",
    "field": "cr:field",
    "fileProperty": "cr:fileProperty",
    "fileObject": "cr:fileObject",
    "fileSet": "cr:fileSet",
    "format": "cr:format",
    "includes": "cr:includes",
    "isLiveDataset": "cr:isLiveDataset",
    "jsonPath": "cr:jsonPath",
    "key": "cr:key",
    "md5": "cr:md5",
    "parentField": "cr:parentField",
    "path": "cr:path",
    "recordSet": "cr:recordSet",
    "references": "cr:references",
    "regex": "cr:regex",
    "repeated": "cr:repeated",
    "replace": "cr:replace",
    "sc": "https://schema.org/",
    "separator": "cr:separator",
    "source": "cr:source",
    "subField": "cr:subField",
    "transform": "cr:transform",
}

# Properties of the schema.org output that are kept as they are.
KEEP = [
    "name", "description", "creator", "publisher", "keywords", "dateCreated",
    "dateModified", "datePublished", "inLanguage", "version", "identifier",
    "sameAs", "isPartOf", "hasPart", "citation", "funding", "temporal",
    "measurementTechnique", "url",
]


def _license(schemaorg):
    lic = schemaorg.get("license")
    if isinstance(lic, list):
        return lic[0] if lic else None
    return lic


def _file_id(key):
    return key.replace(" ", "_")


class CroissantSchema(SchemaorgSchema):
    """Croissant = schema.org Dataset + Croissant vocabulary."""

    def dump(self, obj, *args, **kwargs):
        so = super().dump(obj, *args, **kwargs)
        out = {"@context": CROISSANT_CONTEXT, "@type": "sc:Dataset"}
        if so.get("@id"):
            out["@id"] = so["@id"]
        out["conformsTo"] = CROISSANT_PROFILE
        for k in KEEP:
            if k in so:
                out[k] = so[k]
        lic = _license(so)
        if lic:
            out["license"] = lic
        if "url" not in out:
            out["url"] = obj["links"]["self_html"]
        # Croissant requires datePublished; fall back to the record's.
        out.setdefault("datePublished", obj.get("metadata", {}).get("publication_date"))
        # Croissant wants plain language codes, schema.org output has Language objects.
        langs = obj.get("metadata", {}).get("languages") or []
        if langs:
            out["inLanguage"] = [l["id"] for l in langs]
        out["citeAs"] = so.get("@id") or out["url"]

        entries = obj.get("files", {}).get("entries") or {}
        file_ids = {key: _file_id(key) for key in entries}
        try:
            rsets, formats = record_sets(obj, file_ids)
        except Exception:  # never break the export because of column detection
            rsets, formats = [], {}

        dist = []
        for key, f in entries.items():
            fo = {
                "@type": "cr:FileObject",
                "@id": file_ids[key],
                "name": key,
                "contentUrl": obj["links"]["files"] + f"/{quote(key)}/content",
                "contentSize": f"{f.get('size')} B",
                "encodingFormat": formats.get(key)
                or f.get("mimetype")
                or "application/octet-stream",
            }
            algo, _, digest = (f.get("checksum") or "").partition(":")
            if algo == "md5":
                fo["md5"] = digest
            dist.append(fo)
        if dist:
            out["distribution"] = dist
        if rsets:
            out["recordSet"] = rsets

        rai = rai_properties(obj)
        if rai:
            out["conformsTo"] = [CROISSANT_PROFILE, RAI_PROFILE]
            out.update(rai)
        return out


class CroissantSerializer(MarshmallowSerializer):
    def __init__(self, **options):
        super().__init__(
            format_serializer_cls=JSONSerializer,
            object_schema_cls=CroissantSchema,
            list_schema_cls=None,
            schema_kwargs={"context": {}},
            **options,
        )
