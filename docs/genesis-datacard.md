# Genesis data card export for InvenioRDM v14

This extension adds a **Genesis data card** to every record of an InvenioRDM v14 instance. Genesis data cards are the dataset documentation format of the US Department of Energy's Genesis Mission ([schema and template v2.0.0](https://doi.org/10.18141/3376151)). A card describes a dataset so that both people and machines can tell whether they can find it, get it, read it, reuse it, use it under its governance rules, and use it for AI.

The card is generated from the record on every request. Nothing is stored, and depositors do not need to write a card by hand. The more of the record's metadata and AI-Readiness (`rai:*`) fields are filled in, the more of the card is complete.

- [What a record gets](#what-a-record-gets)
- [Requirements](#requirements)
- [Install](#install)
- [Settings](#settings)
- [Verify](#verify)
- [How a record becomes a card](#how-a-record-becomes-a-card)
- [Getting "Yes" for every capability](#getting-yes-for-every-capability)
- [Validate a card against the schema](#validate-a-card-against-the-schema)
- [Tests](#tests)
- [Rollback](#rollback)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)
- [Credits](#credits)

## What a record gets

| Where | Request | Returns |
|---|---|---|
| Export menu on the record page | `/records/<id>/export/genesis-datacard` | The full card as a Markdown file, `<id>.datacard.md` |
| REST API | `GET /api/records/<id>` with `Accept: text/markdown` | The full card |
| REST API | `GET /api/records/<id>` with `Accept: application/vnd.genesis-datacard+yaml` | The YAML front matter only, for machines |

The full card has two parts, as the Genesis template asks:

1. **YAML front matter** between `---` lines. This is the machine-readable card, and it validates against the Genesis LinkML schema (class `GenesisDatacardClass`).
2. **A Markdown narrative** with the template's headings (Machine Usability Snapshot, Discoverable, Accessible, Interoperable, Reusable, Governed Use, AI Usability). It ends with notes on values that could not be known and a list of fields the record is missing.

[`example.datacard.md`](example.datacard.md) is a complete card for a fictional dataset by Josiah Carberry, the well-known fictional test researcher.

## Requirements

- InvenioRDM **v14** (invenio-app-rdm 14.x).
- The **Croissant export** from this repository (`site/croissant`). The data card uses its column detection to list the variables of CSV, TSV and Parquet files.
- The **Responsible AI fields** from this repository (`site/croissant/rai.py`, configured by `config/2-croissant-rai.cfg`). Without them the card still works, but the governed-use and AI-usability sections stay "No".
- PyYAML, which every InvenioRDM instance already has.

The FAIR² export is not needed.

## Install

1. Back up `invenio.cfg` and tag the current image, so you can roll back:

   ```bash
   cp invenio.cfg invenio.cfg.bak-datacard
   docker tag <your-image>:latest <your-image>:pre-datacard
   ```

2. Copy `site/datacard` into your site package next to `croissant`, for example to `site/my_site/datacard/`. The code imports Croissant with a relative import (`..croissant`), so both folders must be in the same package.

3. Open `config/4-datacard.cfg`, replace `my_site` with your package name, and append the file to the **end** of `invenio.cfg`, after the Croissant blocks. It extends `APP_RDM_RECORD_EXPORTERS` instead of replacing it, so the Croissant and FAIR² exports stay.

4. Rebuild the image and recreate the web and worker containers. No database migration, no custom-field initialisation and no index change is needed.

## Settings

All settings are optional and go in `invenio.cfg`.

| Setting | Default | Used for |
|---|---|---|
| `SITE_UI_URL` | (standard Invenio setting) | Landing page, file location and card id URLs |
| `DATACARD_REPOSITORY_NAME` | The record's publisher, else "InvenioRDM" | The repository named as the card's creator, as the intended repository, and in "current use" |
| `DATACARD_RESTRICTED_ACCESS_NOTE` | "Files are restricted. Access is granted through the repository." | `access_policy.access_restrictions` of records whose files are not public. Say here how people get access at your repository, e.g. "Files are available to signed-in users only." |

## Verify

```bash
curl -s https://<host>/records/<id>/export/genesis-datacard | head -30
curl -s -H 'Accept: application/vnd.genesis-datacard+yaml' https://<host>/api/records/<id> | head -30
```

The record page's Export menu now lists "Genesis Data Card". Check the "Machine Usability Snapshot" table at the start of the narrative: discoverability and accessibility are always "Yes", and the others depend on the record (see below).

## How a record becomes a card

A capability section is written into the card only when every field the schema requires for it can be filled from the record. Otherwise `supports_<capability>` is `"No"`, the section is left out (so the card still validates), and the missing fields are listed at the end of the narrative. The card never invents a value. Facts the repository does not record are written as `"Unknown"`, as the schema allows.

### Discoverability (always "Yes")

| Card field | From the record |
|---|---|
| `datacard.id` | `<SITE_UI_URL>/records/<id>/export/genesis-datacard` |
| `datacard.creation_method` | `Automated` |
| `datacard.created_date`, `updated_date` | Record created and updated dates |
| `identification.name` | Title |
| `identification.version` | Version, turned into `N.N[.N]` (`v1` becomes `1.0`; none becomes `1.0.0`) |
| `identification.primary_id` | DOI, else the landing page URL |
| `identification.project` | Award title of the first funding entry, else `not_applicable` |
| `dataset_description.dataset_summary` | Description (HTML removed) |
| `dataset_description.keywords` | Subjects |
| `dataset_description.purpose` | AI-Readiness "Intended use cases" (`rai:dataUseCases`) |
| `dataset_description.collection_methodology` | The "Methods" additional description, else `rai:dataCollection` |
| `dataset_description.limitations` | `rai:dataLimitations` |
| `authors`, `contributors`, `contact` | Creators and contributors with ORCID and first affiliation (with ROR). The contact is the first creator |
| `research_organizations` | All creator and contributor affiliations, else the publisher |
| `sponsor_organizations` | Funding: funder (with ROR), award number and title |
| `product_type` | Resource type (`dataset*` becomes `Dataset`, `software` becomes `Computer_Related`, and so on) |
| `sensitivity` | `Public` for public records, else `Unclassified_Uncontrolled`. See [Known limitations](#known-limitations) |
| `workflow` | `Published`, plus the embargo date if there is one |

### Accessibility (always "Yes")

Access level `Open` when record and files are public, else `Restricted` with `authorization_required: [Account]` and the `DATACARD_RESTRICTED_ACCESS_NOTE`. The landing page, the files URL, the repository and the total file size are filled in.

### Interoperability

Needs all three of:

| Card field | From the record |
|---|---|
| `data_structure.features` | Column names and types of tabular files, found by the Croissant export |
| `provenance.was_generated_by` | `rai:dataCollection`, else the Methods description |
| `provenance.processing_steps` | `rai:dataPreprocessingProtocol` |

Also filled when present: file formats and modality (`tabular` for CSV, TSV, Parquet and Excel), language, issued and modified dates, collection start and end (from a "Collected" date range with full dates), and related resources from related identifiers (DataCite relation types mapped to the schema's).

### Reusability

Needs all three data-quality fields:

| Card field | From the record |
|---|---|
| `data_quality.completeness` | `rai:dataCollectionMissingData` |
| `data_quality.known_issues` | `rai:dataLimitations` |
| `data_quality.validation_methods` | The part of the Methods description under a heading that contains "Validation", "Quality" or "Verification", else `rai:dataAnnotationAnalysis` |

Also filled: license (first rights entry, with SPDX id where known), preferred citation (creators, title, year, publisher, DOI) and integrity (file checksums; one checksum per file if all files use the same algorithm).

### Governed use

Needs `rai:personalSensitiveInformation` and `rai:dataUseCases`.

- **Intended use** is `rai:dataUseCases`; **out-of-scope use** is `rai:dataLimitations`.
- **Privacy, PII and PHI** are `"No"` only if the first sentence of the personal-information statement plainly says there is none ("None.", "No.", "Not applicable", "No personal ..."). Anything else, including "None of a sensitive nature", becomes `"Pending_Review"`, so a person has to look.
- **Rights and release:** public records with an open license (CC, MIT, Apache, ODC) need no agreement and have `public_release_status: Approved`. Other records need an agreement (`LICENSE` or `OTHER`) and are `Pending`.
- **Export control, foreign-national access, record status, DOE data management plan and OSTI E-Link 2 compliance** are not recorded in InvenioRDM, so they are always `"Unknown"`. IRB approval is `not_applicable` when there is no PII, else `"Unknown"`. The narrative's notes list every "Unknown".

### AI usability

Needs `rai:dataUseCases`, `rai:dataBiases` and `rai:dataSocialImpact`.

- Public records: training, inference and evaluation use are `Conditional`, on condition of staying within the stated use cases and limitations. Restricted records: `No`.
- `restrictions` combines intended use and limitations; `bias_risks` and `safety_considerations` are the biases and social-impact statements.
- `human_review_required` is `No` only for public records with no PII.

If only some of these fields are filled, the narrative still shows the biases and social-impact text under "AI Usability (narrative only)".

## Getting "Yes" for every capability

Fill these on the record (the AI-Readiness fields are in the "Responsible AI" sections of the upload form):

1. Upload at least one CSV, TSV or Parquet file, so its columns can be read.
2. "Data collection" and "Preprocessing".
3. "Missing data", "Limitations", and either a Methods description with a "Validation" heading or "Annotation analysis".
4. "Personal and sensitive information" and "Intended use cases".
5. "Known biases" and "Social impact".

For a complete discoverability section, also give creators an affiliation and add funding with an award title. Otherwise the card falls back to the publisher and `not_applicable`, and says so at the end of the narrative.

## Validate a card against the schema

The Genesis LinkML schema v2.0.0 is bundled in [`schema/genesis_datacard.yaml`](../schema/genesis_datacard.yaml). Validate the YAML front matter with [LinkML](https://linkml.io/):

```bash
curl -s -H 'Accept: application/vnd.genesis-datacard+yaml' https://<host>/api/records/<id> > card.yaml
uvx --from linkml linkml-validate --schema schema/genesis_datacard.yaml --target-class GenesisDatacardClass card.yaml
```

(`pip install linkml` and then `linkml-validate ...` works as well.) A valid card prints `No issues found`.

## Tests

`tests/test_datacard.py` runs the mapper on fictional records (complete, without AI-Readiness fields, and restricted) and checks the result. It needs only Python and PyYAML, not an Invenio instance:

```bash
python tests/test_datacard.py
LINKML_VALIDATE="uvx --from linkml linkml-validate" python tests/test_datacard.py
```

The second command also validates each card against the bundled schema. To check the copy in your site package instead, set `SITE_PARENT=<dir containing your site package> SITE_PACKAGE=my_site`. `DATACARD_WRITE_EXAMPLE=1` rewrites `docs/example.datacard.md`.

## Rollback

Remove the "Genesis data card export" block from `invenio.cfg` (or restore `invenio.cfg.bak-datacard`), and delete `site/my_site/datacard/`. Then rebuild and recreate the containers, or simply run the tagged `pre-datacard` image. Nothing is stored in the database or the search index, so there is nothing else to undo.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| "Genesis Data Card" is not in the Export menu | The config block is not at the end of `invenio.cfg`, or a later block replaces `APP_RDM_RECORD_EXPORTERS` instead of extending it |
| `ModuleNotFoundError: my_site.datacard` | `my_site` was not replaced with your package name, or the image was not rebuilt |
| The API returns JSON instead of the card | Check the `Accept` header. Browsers send `text/html`; use `curl -H 'Accept: text/markdown'` |
| Interoperability is "No" although a CSV is attached | The Croissant export could not read the file's columns (too large, unknown encoding, or a draft). Check the Croissant export of the same record for a `recordSet` |
| Restricted records say "Files are restricted ..." | Set `DATACARD_RESTRICTED_ACCESS_NOTE` to your own access rule |

## Known limitations

- **Sensitivity is assumed, not recorded.** InvenioRDM has no classification field, so every card says "not classified, not CUI, not UCNI": `Public` for public records and `Unclassified_Uncontrolled` otherwise. Do not deploy this export unchanged on a repository that may hold classified or controlled information.
- Governance facts that InvenioRDM does not record stay `"Unknown"` (see [Governed use](#governed-use)).
- The card reflects the record at the time of the request. `datacard_version` is always `1.0.0`, and the change log has one entry.
- Only one contact (the first creator) and one license (the first rights entry) are written.
- Only the `dataset` card type of the schema's `xCard` is produced.

## Credits

- Genesis data card schema and template v2.0.0: McSpadden, D., Anna Kuchar, O., Walker, V., Neher, C., Luca Bez, J., Biven, L., & Thomas Jefferson National Accelerator Facility (2026). *Genesis Data Card Schema, Template and Supporting Tools*. TJNAF. https://doi.org/10.18141/3376151. MIT License, © 2026 Department of Energy, Office of Science; see [`schema/LICENSE`](../schema/LICENSE).
- [LinkML](https://linkml.io/) is used for validation only and is not bundled.
