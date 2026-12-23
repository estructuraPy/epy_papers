from __future__ import annotations

import base64

import pytest

from epy_papers._core import _diagrams

FENCE = "Before.\n\n```flow\na -> b\n```\n\nAfter.\n"


class _StandInOwner:
    """The five calls the export door makes of the owner of the vocabulary."""

    def diagram_kinds(self) -> tuple[str, ...]:
        return ("flow",)

    def diagram_kind_name(self, kind: str, language: str) -> str:
        return {"es": "Flujo", "en": "Flow"}[language]

    def diagram_sample(self, kind: str, language: str) -> str:
        return "a -> b"

    def diagram_validate(self, kind: str, source: str) -> None:
        if not source.strip():
            raise ValueError("an empty diagram")

    def diagram_html(
        self, kind: str, source: str, identity_id: str, language: str
    ) -> str:
        return (
            f"<figure data-id='{identity_id}' data-lang='{language}'>"
            f"{source}</figure>"
        )


@pytest.fixture
def owner(monkeypatch: pytest.MonkeyPatch) -> _StandInOwner:
    stand_in = _StandInOwner()
    monkeypatch.setattr(_diagrams, "diagram_owner", lambda: stand_in)
    monkeypatch.setattr(_diagrams, "epy_docs_available", lambda: True)
    return stand_in


def test_the_identity_is_the_applied_theme_when_epy_docs_publishes_it(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(_diagrams, "identity_ids", lambda: ("academic",))
    monkeypatch.setattr(_diagrams, "_active", _diagrams.DEFAULT_IDENTITY)
    _diagrams.set_identity("academic")
    assert _diagrams.diagram_identity() == "academic"


def test_a_custom_theme_draws_with_the_default_identity(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(_diagrams, "identity_ids", lambda: ("academic",))
    monkeypatch.setattr(_diagrams, "_active", "academic")
    _diagrams.set_identity("my-theme")
    assert _diagrams.diagram_identity() == _diagrams.DEFAULT_IDENTITY


def test_applying_a_theme_sets_the_diagram_identity(
    monkeypatch: pytest.MonkeyPatch,
):
    from epy_papers._core import _themes

    seen: list[str] = []
    monkeypatch.setattr(_themes, "set_identity", seen.append)
    monkeypatch.setattr(_themes, "ACTIVE_THEME_ID", _diagrams.DEFAULT_IDENTITY)
    _themes.set_active(_diagrams.DEFAULT_IDENTITY)
    assert seen == [_diagrams.DEFAULT_IDENTITY]


def test_expand_replaces_the_fence_by_the_owners_raw_html_fence(
    owner: _StandInOwner, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(_diagrams, "diagram_identity", lambda: "academic")
    out = _diagrams.expand(FENCE, "es")
    assert "```{=html}" in out
    assert "<figure data-id='academic' data-lang='es'>a -> b</figure>" in out
    assert "```flow" not in out


def test_expand_leaves_text_without_a_diagram_fence_alone(
    owner: _StandInOwner,
):
    plain = "Text.\n\n```python\nx = 1\n```\n"
    assert _diagrams.expand(plain, "en") == plain


def test_expand_names_the_line_of_a_fence_the_owner_rejects(
    owner: _StandInOwner,
):
    from epy_export.epy_suite_connect import DiagramError

    with pytest.raises(DiagramError, match="flow diagram at line 3"):
        _diagrams.expand("Text.\n\n```flow\n\n```\n", "en")


def test_without_epy_docs_the_fence_stays_the_code_block_it_is(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(_diagrams, "epy_docs_available", lambda: False)
    assert _diagrams.expand(FENCE, "en") == FENCE
    assert _diagrams.inline_html(FENCE, "en") == FENCE


def test_inline_html_puts_the_figure_in_as_a_block_of_its_own(
    owner: _StandInOwner, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(_diagrams, "diagram_identity", lambda: "academic")
    out = _diagrams.inline_html(FENCE, "en")
    assert (
        "\n<figure data-id='academic' data-lang='en'>a -> b</figure>\n\n"
        in out
    )
    assert out.startswith("Before.") and out.endswith("After.\n")
    assert "```" not in out


def test_inline_html_refuses_a_source_the_owner_rejects(owner: _StandInOwner):
    with pytest.raises(ValueError, match="an empty diagram"):
        _diagrams.inline_html("```flow\n\n```\n", "en")


class _ImageOwner(_StandInOwner):
    """The owner that also draws a diagram into an image file."""

    def diagram_write(
        self, kind: str, source: str, identity_id: str, language: str, path
    ):
        path.write_bytes(PNG)
        return path


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/"
    "iZk9HQAAAABJRU5ErkJggg=="
)


@pytest.fixture
def image_owner(monkeypatch: pytest.MonkeyPatch) -> _ImageOwner:
    stand_in = _ImageOwner()
    monkeypatch.setattr(_diagrams, "diagram_image_owner", lambda: stand_in)
    monkeypatch.setattr(_diagrams, "epy_docs_available", lambda: True)
    return stand_in


def test_expand_images_replaces_the_fence_by_a_link_to_a_drawn_file(
    image_owner: _ImageOwner, tmp_path
):
    out = _diagrams.expand_images(FENCE, "en", tmp_path)
    assert "```flow" not in out
    assert f"![]({(tmp_path / 'diagram_1.png').as_posix()})" in out
    assert (tmp_path / "diagram_1.png").read_bytes() == PNG


def test_expand_images_is_unchanged_without_epy_docs(
    monkeypatch: pytest.MonkeyPatch, tmp_path
):
    monkeypatch.setattr(_diagrams, "epy_docs_available", lambda: False)
    folder = tmp_path / "images"
    folder.mkdir()
    assert _diagrams.expand_images(FENCE, "en", folder) == FENCE
    assert list(folder.iterdir()) == []
