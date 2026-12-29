"""Genesis data card export (schema v2.0.0) for InvenioRDM v14.

Genesis data cards are the dataset documentation format of the US DOE Genesis
Mission (https://doi.org/10.18141/3376151).

The card is one Markdown file: YAML front matter (validated against the Genesis
LinkML schema) + a Markdown narrative. Built from the record metadata, the
AI-Readiness (rai:*) custom fields and the Croissant record sets (column names
and types of CSV/TSV files). Capabilities that cannot be filled completely are
set to "No" and listed at the end of the card.
"""
import yaml
from flask import current_app
from flask_resources.serializers import BaseSerializer

from .mapper import map_record, to_markdown

TYPES = {"sc:Integer": "integer", "sc:Float": "float", "sc:Boolean": "boolean",
         "sc:Date": "date", "sc:DateTime": "datetime", "sc:Text": "string"}


def _columns(obj):
    """Column (name, type) pairs of the record's tabular files, via Croissant."""
    try:
        from ..croissant.recordsets import record_sets
        entries = (obj.get("files") or {}).get("entries") or {}
        rsets, _ = record_sets(obj, {k: k.replace(" ", "_") for k in entries})
    except Exception:
        return None
    cols, seen = [], set()
    for rs in rsets:
        for f in rs.get("field") or []:
            name = f.get("name")
            if name and name not in seen:
                seen.add(name)
                cols.append((name, TYPES.get(f.get("dataType"), "string")))
    return cols or None


def build(obj):
    cfg = current_app.config
    base = (cfg.get("SITE_UI_URL") or "").rstrip("/")
    kwargs = {}
    if cfg.get("DATACARD_RESTRICTED_ACCESS_NOTE"):
        kwargs["restricted_note"] = cfg["DATACARD_RESTRICTED_ACCESS_NOTE"]
    if cfg.get("DATACARD_REPOSITORY_NAME"):
        kwargs["repository_name"] = cfg["DATACARD_REPOSITORY_NAME"]
    return map_record(obj, columns=_columns(obj), base_url=base, **kwargs)


class DatacardMarkdownSerializer(BaseSerializer):
    """Full card: YAML front matter + Markdown narrative."""

    def serialize_object(self, obj):
        card, gaps, rai = build(obj)
        return to_markdown(card, gaps, rai)

    def serialize_object_list(self, obj_list):
        return "\n\n".join(self.serialize_object(h) for h in obj_list.get("hits", {}).get("hits", []))


class DatacardYAMLSerializer(BaseSerializer):
    """Front matter only (the machine-readable part)."""

    def serialize_object(self, obj):
        card, _gaps, _rai = build(obj)
        return yaml.safe_dump(card, sort_keys=False, allow_unicode=True, width=100)

    def serialize_object_list(self, obj_list):
        return yaml.safe_dump_all([build(h)[0] for h in obj_list.get("hits", {}).get("hits", [])],
                                  sort_keys=False, allow_unicode=True)
