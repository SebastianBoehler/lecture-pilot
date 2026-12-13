from io import BytesIO
from zipfile import ZipFile

import pytest


@pytest.mark.parametrize(
    ("path", "kind", "media_type", "part", "content_type"),
    [
        (
            "notes/reader.docx",
            "document",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "word/document.xml",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
        ),
        (
            "slides/lecture.pptx",
            "presentation",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "ppt/presentation.xml",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
        ),
        (
            "data/results.xlsx",
            "spreadsheet",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "xl/workbook.xml",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
        ),
    ],
)
def test_upload_accepts_macro_free_ooxml_documents(
    client,
    course,
    path: str,
    kind: str,
    media_type: str,
    part: str,
    content_type: str,
) -> None:
    payload = _ooxml(part=part, content_type=content_type)

    response = client.post(
        course + "/materials",
        files={"files": (path, payload, media_type)},
    )

    assert response.status_code == 200
    assert response.json()["files"][0]["kind"] == kind


def test_upload_rejects_generic_zip_disguised_as_powerpoint(client, course) -> None:
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        archive.writestr("notes.txt", "not a presentation")

    response = client.post(
        course + "/materials",
        files={"files": ("fake.pptx", payload.getvalue(), "application/octet-stream")},
    )

    [result] = response.json()["results"]
    assert result["status"] == "rejected"
    assert result["error"] == "fake.pptx: File contents do not match the requested file type."
    assert response.json()["files"] == []


def test_upload_rejects_macro_payload_inside_xlsx_container(client, course) -> None:
    payload = _ooxml(
        part="xl/workbook.xml",
        content_type=("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"),
        extra_part="xl/vbaProject.bin",
    )

    response = client.post(
        course + "/materials",
        files={"files": ("unsafe.xlsx", payload, "application/octet-stream")},
    )

    [result] = response.json()["results"]
    assert result["status"] == "rejected"
    assert result["error"] == "unsafe.xlsx: File contents do not match the requested file type."
    assert response.json()["files"] == []


def _ooxml(*, part: str, content_type: str, extra_part: str | None = None) -> bytes:
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                f'<Override PartName="/{part}" ContentType="{content_type}"/>'
                "</Types>"
            ),
        )
        archive.writestr(part, "<root/>")
        if extra_part:
            archive.writestr(extra_part, b"macro")
    return payload.getvalue()
