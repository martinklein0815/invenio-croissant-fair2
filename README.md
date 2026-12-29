# Croissant, FAIR² and Genesis data card exports for InvenioRDM v14

Machine-learning-ready metadata exports for [InvenioRDM](https://inveniordm.docs.cern.ch/) v14, added through the instance's site package and `invenio.cfg`. No Invenio package needs to be forked.

| Part | Adds |
|---|---|
| `site/croissant/` | **Croissant 1.1** export: an Export menu entry, an API format and FAIR Signposting. Files get size and MD5. CSV/TSV/Parquet columns are detected as record sets. |
| `site/croissant/rai.py` | 19 **Responsible AI** (Croissant RAI 1.0) custom fields in four upload-form sections, exported as `rai:*`. |
| `site/fair2/` | **[FAIR²](https://fair2.ai/)** export (spec v1.7.4) on top of Croissant: methods, CRO/CRediT contributor roles, data article, provenance, access tier and embargo. |
| `site/datacard/` | **[Genesis data card](https://doi.org/10.18141/3376151)** export (schema v2.0.0): a Markdown card with YAML front matter, generated from the record and its `rai:*` fields, that validates against the Genesis LinkML schema. |

After deployment, every record offers:

| Format | Export | API `Accept` on `/api/records/<id>` |
|---|---|---|
| Croissant | `/records/<id>/export/croissant` | `application/ld+json;profile="http://mlcommons.org/croissant/1.1"` |
| FAIR² | `/records/<id>/export/fair2` | `application/ld+json;profile="https://fair2.ai/spec"` |
| Genesis data card | `/records/<id>/export/genesis-datacard` | `text/markdown` (full card) or `application/vnd.genesis-datacard+yaml` (front matter only) |

## Quick start

1. Copy `site/croissant`, `site/fair2` and `site/datacard` into your site package (e.g. `site/my_site/`).
2. In `config/*.cfg`, replace `my_site` with your package name. Then append the files, in order, to the **end** of `invenio.cfg`.
3. Rebuild the image and recreate the web and worker containers.
4. Run `invenio rdm-records custom-fields init`, then reload nginx.

Optional: set `FAIR2_SIGNED_IN_FIELD = ("<custom field>", "<value>")` so restricted records readable by every signed-in user get FAIR² tier L1 instead of L2.

The full guide covers requirements, verification, how records are mapped, rollback and troubleshooting: [`docs/deployment-guide.html`](docs/deployment-guide.html). To read it rendered, download the file or open it through an HTML preview service.

The data card export has its own guide: [`docs/genesis-datacard.md`](docs/genesis-datacard.md). It needs the Croissant export and works best with the Responsible AI fields; FAIR² is not needed. Optional settings: `DATACARD_REPOSITORY_NAME` and `DATACARD_RESTRICTED_ACCESS_NOTE`.

## Tests

`tests/test_fair2.py` serializes five sample records and validates them against the FAIR² SHACL shapes. It needs the instance's Python environment and `pyshacl`:

```bash
git clone https://github.com/fair-squared/fair2-spec
SITE_PARENT=site/.. SITE_PACKAGE=my_site FAIR2_SPEC=fair2-spec python tests/test_fair2.py
```

Expected result: every case conforms except `no_article`, because FAIR² requires a data article. Records provide one via a related identifier with relation "Is described by".

`tests/test_data_article.py` checks that the data article is never a data card record (resource type `datacard`, set on the related identifier or found by looking up a record on the same site): `SITE_PARENT=site/.. SITE_PACKAGE=my_site python tests/test_data_article.py`.

`tests/test_datacard.py` checks the data card mapper on three fictional records. It needs only PyYAML; with LinkML it also validates the cards against the bundled schema:

```bash
LINKML_VALIDATE="uvx --from linkml linkml-validate" python tests/test_datacard.py
```

## Examples

`docs/example.croissant.json`, `docs/example.fair2.json` and `docs/example.datacard.md` are exports of a fictional test dataset (creator: Josiah Carberry, the well-known fictional test researcher).

## License

MIT, see [LICENSE](LICENSE). Exceptions: the bundled FAIR² context and Genesis schema, described below.

## Third-party content

`site/fair2/context.py` contains the FAIR² JSON-LD context v1.7.4 from [fair-squared/fair2-spec](https://github.com/fair-squared/fair2-spec). It is © Senscience, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

`schema/genesis_datacard.yaml` is the unmodified Genesis data card LinkML schema v2.0.0 from *Genesis Data Card Schema, Template and Supporting Tools* (McSpadden et al., Thomas Jefferson National Accelerator Facility, 2026, [doi:10.18141/3376151](https://doi.org/10.18141/3376151)). It is © 2026 Department of Energy, Office of Science, licensed under the MIT License, see [`schema/LICENSE`](schema/LICENSE). It is used only to validate cards.
