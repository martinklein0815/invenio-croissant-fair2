# Croissant and FAIR² exports for InvenioRDM v14

Machine-learning-ready metadata exports for [InvenioRDM](https://inveniordm.docs.cern.ch/) v14, added through the instance's site package and `invenio.cfg`. No Invenio package needs to be forked.

| Part | Adds |
|---|---|
| `site/croissant/` | **Croissant 1.1** export: an Export menu entry, an API format and FAIR Signposting. Files get size and MD5. CSV/TSV/Parquet columns are detected as record sets. |
| `site/croissant/rai.py` | 19 **Responsible AI** (Croissant RAI 1.0) custom fields in four upload-form sections, exported as `rai:*`. |
| `site/fair2/` | **[FAIR²](https://fair2.ai/)** export (spec v1.7.4) on top of Croissant: methods, CRO/CRediT contributor roles, data article, provenance, access tier and embargo. |

After deployment, every record offers:

| Format | Export | API `Accept` on `/api/records/<id>` |
|---|---|---|
| Croissant | `/records/<id>/export/croissant` | `application/ld+json;profile="http://mlcommons.org/croissant/1.1"` |
| FAIR² | `/records/<id>/export/fair2` | `application/ld+json;profile="https://fair2.ai/spec"` |

## Quick start

1. Copy `site/croissant` and `site/fair2` into your site package (e.g. `site/my_site/`).
2. In `config/*.cfg`, replace `my_site` with your package name. Then append the files, in order, to the **end** of `invenio.cfg`.
3. Rebuild the image and recreate the web and worker containers.
4. Run `invenio rdm-records custom-fields init`, then reload nginx.

Optional: set `FAIR2_SIGNED_IN_FIELD = ("<custom field>", "<value>")` so restricted records readable by every signed-in user get FAIR² tier L1 instead of L2.

The full guide covers requirements, verification, how records are mapped, rollback and troubleshooting: [`docs/deployment-guide.html`](docs/deployment-guide.html). To read it rendered, download the file or open it through an HTML preview service.

## Tests

`tests/test_fair2.py` serializes five sample records and validates them against the FAIR² SHACL shapes. It needs the instance's Python environment and `pyshacl`:

```bash
git clone https://github.com/fair-squared/fair2-spec
SITE_PARENT=site/.. SITE_PACKAGE=my_site FAIR2_SPEC=fair2-spec python tests/test_fair2.py
```

Expected result: every case conforms except `no_article`, because FAIR² requires a data article. Records provide one via a related identifier with relation "Is described by".

`tests/test_data_article.py` checks that the data article is never a data card record (resource type `datacard`, set on the related identifier or found by looking up a record on the same site): `SITE_PARENT=site/.. SITE_PACKAGE=my_site python tests/test_data_article.py`.

## Examples

`docs/example.croissant.json` and `docs/example.fair2.json` are exports of a fictional test dataset (creator: Josiah Carberry, the well-known fictional test researcher).

## License

MIT, see [LICENSE](LICENSE). Exception: the bundled FAIR² context, described below.

## Third-party content

`site/fair2/context.py` contains the FAIR² JSON-LD context v1.7.4 from [fair-squared/fair2-spec](https://github.com/fair-squared/fair2-spec). It is © Senscience, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
