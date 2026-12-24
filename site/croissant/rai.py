"""Croissant Responsible AI (RAI 1.0) fields as InvenioRDM custom fields.

Stored as custom_fields["rai:<property>"] (free text), shown on the deposit form
in four sections that follow the RAI spec's use cases, and exported as
rai:<property> in the Croissant (and FAIR²) JSON-LD.
"""

from invenio_i18n import lazy_gettext as _
from invenio_records_resources.services.custom_fields import TextCF

RAI_NAMESPACE = "http://mlcommons.org/croissant/RAI/"
RAI_PROFILE = "http://mlcommons.org/croissant/RAI/1.0"

# (property, label, help text), grouped by RAI use case.
SECTIONS = [
    (_("Responsible AI: data life cycle"), [
        ("dataCollection", _("Data collection"),
         _("How the data was collected, by whom, with which instruments or sources.")),
        ("dataCollectionType", _("Collection type"),
         _("E.g. surveys, sensors, web scraping, simulation, experiments, manual entry.")),
        ("dataCollectionMissingData", _("Missing data"),
         _("Which data is missing and why.")),
        ("dataCollectionRawData", _("Raw data"),
         _("Where the raw data comes from and whether it is available.")),
        ("dataPreprocessingProtocol", _("Preprocessing"),
         _("Steps taken to clean, filter, normalize or transform the data.")),
    ]),
    (_("Responsible AI: compliance"), [
        ("personalSensitiveInformation", _("Personal or sensitive information"),
         _("Personal, sensitive or protected data in the dataset and how it is handled. Write 'None' if there is none.")),
        ("dataManipulationProtocol", _("Data manipulation"),
         _("Changes made to the data, e.g. anonymization or aggregation.")),
        ("dataImputationProtocol", _("Imputation"),
         _("How missing values were filled in, if at all.")),
        ("dataReleaseMaintenancePlan", _("Release and maintenance plan"),
         _("Planned updates, versioning and how long the data will be maintained.")),
    ]),
    (_("Responsible AI: labeling"), [
        ("dataAnnotationProtocol", _("Annotation protocol"),
         _("How labels or annotations were created and checked.")),
        ("dataAnnotationPlatform", _("Annotation platform"),
         _("Tools or platforms used for annotation.")),
        ("dataAnnotationAnalysis", _("Annotation analysis"),
         _("Agreement measures or other quality analysis of the annotations.")),
        ("annotationsPerItem", _("Annotations per item"),
         _("How many annotations each item received.")),
        ("annotatorDemographics", _("Annotator demographics"),
         _("Who the annotators were, as far as relevant.")),
        ("machineAnnotationTools", _("Machine annotation tools"),
         _("Models or software used to create annotations automatically.")),
    ]),
    (_("Responsible AI: safety and fairness"), [
        ("dataUseCases", _("Intended use cases"),
         _("What the data is suitable for, and what it should not be used for.")),
        ("dataLimitations", _("Limitations"),
         _("Known limitations, e.g. coverage, size, quality or generalizability.")),
        ("dataBiases", _("Known biases"),
         _("Known or suspected biases in the data.")),
        ("dataSocialImpact", _("Social impact"),
         _("Possible positive or negative effects on people or society.")),
    ]),
]

RAI_PROPERTIES = [p for _s, fields in SECTIONS for p, _l, _d in fields]

RAI_FIELDS = [TextCF(name=f"rai:{p}") for p in RAI_PROPERTIES]

RAI_UI_SECTIONS = [
    {
        "section": section,
        "fields": [
            {
                "field": f"rai:{p}",
                "ui_widget": "TextArea",
                "props": {
                    "label": label,
                    "description": help_text,
                    "placeholder": "",
                    "icon": "",
                },
            }
            for p, label, help_text in fields
        ],
    }
    for section, fields in SECTIONS
]


def rai_properties(obj):
    """Return {"rai:<prop>": value} for a serialized record dict."""
    cf = obj.get("custom_fields") or {}
    out = {}
    for p in RAI_PROPERTIES:
        v = cf.get(f"rai:{p}")
        if isinstance(v, str) and v.strip():
            out[f"rai:{p}"] = v.strip()
    # Collection timeframe from the record's "collected" dates.
    frames = []
    for d in (obj.get("metadata") or {}).get("dates") or []:
        if (d.get("type") or {}).get("id") == "collected" and d.get("date"):
            frames.extend(x for x in d["date"].split("/") if x)
    if frames and out:
        out["rai:dataCollectionTimeframe"] = frames
    return out
