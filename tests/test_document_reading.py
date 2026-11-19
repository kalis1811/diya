import zipfile

import pytest

from brain.document_reading import MAX_DOCX_MEMBER_BYTES, _extract_docx


def test_docx_rejects_oversized_expanded_member(tmp_path):
    path = tmp_path / "bomb.docx"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"x" * (MAX_DOCX_MEMBER_BYTES + 1))

    with pytest.raises(ValueError, match="oversized archive member"):
        _extract_docx(path)
