from __future__ import annotations

import json
from importlib import resources

import epy_papers as ep


def _raw() -> dict:
    text = (
        resources.files("epy_papers._config._catalogs")
        .joinpath("journals.epyson")
        .read_text(encoding="utf-8")
    )
    return json.loads(text)


def test_the_catalog_declares_its_own_identity() -> None:
    assert _raw()["catalog_id"] == "journals"


def test_every_journal_profile_is_served_without_the_identity_key() -> None:
    served = ep.load_journals()
    assert "catalog_id" not in served
    structural = {k for k in _raw() if k.startswith("_") or k == "catalog_id"}
    assert set(_raw()) - structural <= set(served)
