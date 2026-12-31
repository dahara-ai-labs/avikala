"""A later version may keep a file of its own beside ``corrections.json``. This
one leaves such a file as it is, whatever it does with the rest of the folder,
and takes it away with its document."""

from pathlib import Path

from findings_support import looked_at, put
from library_support import answered, document, listed, page, read
from library_support import taken as given
from test_app_language import HINDI, app, choose, downloaded, send
from test_app_unsure import a_document, unsure

_UNKNOWN = ("columns.json", "joined.json")


def test_a_file_that_is_not_known_lives_until_its_document_is_deleted(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    content = a_document((HINDI, HINDI), (unsure("p1-1"), unsure("p1-2")))
    with app(folder, how_sure=True) as one:
        id_ = given(one, content)
        read(one, id_)
        [mark, other] = page(one, id_, 1)["findings"]
        kept = answered(one.call(f"/api/documents/{id_}/corrections"))
        put(one, {**kept, "corrections": [looked_at(mark["id"])]}, document=id_)
        [saved] = folder.glob("*/*/corrections.json")
        unknown = [saved.with_name(name) for name in _UNKNOWN]
        for file in unknown:
            file.write_text(f'{{"of": "{file.name}"}}', encoding="utf-8")

        kept = answered(one.call(f"/api/documents/{id_}/corrections"))
        entries = [looked_at(mark["id"]), looked_at(other["id"])]
        status, told = put(one, {**kept, "corrections": entries}, document=id_)
        assert status == 200, told
        assert choose(one, id_, language="bn") == 204
        assert choose(one, id_) == 204
        document(one, id_)
        listed(one)
        downloaded(one, id_, "markdown")
    # Also a new start of the app leaves them as they are.
    with app(folder, how_sure=True) as one:
        listed(one)
        document(one, id_)
        after = [file.read_text(encoding="utf-8") for file in unknown]
        status, told = send(one, "DELETE", f"/api/documents/{id_}", b"")

    assert after == [f'{{"of": "{name}"}}' for name in _UNKNOWN]
    assert status in (200, 204), told
    assert not [file for file in unknown if file.exists()]
    assert not saved.parent.exists()
