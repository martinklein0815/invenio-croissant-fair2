"""dataArticle must never be a data card record.

Usage: SITE_PARENT=<dir containing your site package> SITE_PACKAGE=my_site python test_data_article.py
Needs the instance venv (imports the fair2 package).
"""
import importlib
import os
import sys
from unittest import mock

sys.path.insert(0, os.environ.get("SITE_PARENT", "."))
fair2 = importlib.import_module(os.environ.get("SITE_PACKAGE", "my_site") + ".fair2")

B = "https://repository.example.org/records/"
card = {"identifier": B + "card0-00001", "scheme": "url", "relation_type": {"id": "isdescribedby"}}
paper = {"identifier": B + "paper-00001", "scheme": "url", "relation_type": {"id": "isdescribedby"}}
TYPES = {B + "card0-00001": "datacard", B + "paper-00001": "publication-datapaper"}

with mock.patch.object(fair2, "_local_resource_type", lambda url: TYPES.get(url)):
    da = fair2.data_article
    assert da({"related_identifiers": [dict(card, resource_type={"id": "datacard"}), paper]}) == paper["identifier"]
    assert da({"related_identifiers": [card, paper]}) == paper["identifier"]  # found by local lookup
    assert da({"related_identifiers": [card]}) is None
    assert da({"related_identifiers": [paper, card]}) == paper["identifier"]
    assert da({"related_identifiers": [{"identifier": "10.1234/x", "scheme": "doi",
                                        "relation_type": {"id": "isdescribedby"}}]}) == "https://doi.org/10.1234/x"
print("data_article: all checks passed")
