"""Unit tests for F12 questionnaire XLSX/CSV importer (T3)."""

from __future__ import annotations

import io

import pytest
from fastapi import HTTPException
from openpyxl import Workbook

from app.modules.questionnaires.importer import (
    MAX_QUESTIONS,
    MAX_UPLOAD_BYTES,
    parse_questionnaire_bytes,
    sanitize_export_cell,
)

pytestmark = pytest.mark.unit


def _make_xlsx(rows: list[list[object]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def test_valid_xlsx_and_formulas_ignored():
    data = _make_xlsx(
        [
            ["ID", "Pregunta"],
            ["1", "¿Utilizan MFA para administradores?"],
            ["2", "=HYPERLINK(\"http://evil.test\",\"click\")"],
            ["3", ""],
            ["4", "¿Realizan copias de seguridad periódicas?"],
        ]
    )
    fmt, col, questions = parse_questionnaire_bytes(
        content=data, filename="cuestionario.xlsx"
    )
    assert fmt == "xlsx"
    assert col == "Pregunta"
    assert questions == [
        "¿Utilizan MFA para administradores?",
        "¿Realizan copias de seguridad periódicas?",
    ]


def test_rejects_over_2mb():
    oversized = b"a" * (MAX_UPLOAD_BYTES + 1)
    with pytest.raises(HTTPException) as exc:
        parse_questionnaire_bytes(content=oversized, filename="big.csv")
    assert exc.value.status_code == 413


def test_rejects_over_500_rows():
    lines = ["Pregunta"] + [f"Pregunta numero {i}?" for i in range(MAX_QUESTIONS + 1)]
    content = "\n".join(lines).encode("utf-8")
    with pytest.raises(HTTPException) as exc:
        parse_questionnaire_bytes(content=content, filename="many.csv")
    assert exc.value.status_code == 400


def test_csv_with_bom_and_latin1_and_empty_cells():
    bom_csv = "\ufeffCodigo;Pregunta\n1;¿Tiene política de seguridad?\n2;\n".encode(
        "utf-8"
    )
    fmt, col, questions = parse_questionnaire_bytes(
        content=bom_csv, filename="bom.csv"
    )
    assert fmt == "csv"
    assert col == "Pregunta"
    assert questions == ["¿Tiene política de seguridad?"]

    latin1_csv = "Pregunta\n¿Cifran los respaldos críticos?\n".encode("latin-1")
    _, _, q_latin = parse_questionnaire_bytes(content=latin1_csv, filename="l1.csv")
    assert q_latin == ["¿Cifran los respaldos críticos?"]


def test_fake_xlsx_rejected():
    with pytest.raises(HTTPException) as exc:
        parse_questionnaire_bytes(
            content=b"not a real zip or xlsx file", filename="malware.xlsx"
        )
    assert exc.value.status_code == 400


def test_sanitize_export_cell_neutralizes_formula_injection():
    assert sanitize_export_cell("=CMD|'/C calc'!A0") == "'=CMD|'/C calc'!A0"
    assert sanitize_export_cell(" =1+1") == "' =1+1"
    assert sanitize_export_cell("+1+1") == "'+1+1"
    assert sanitize_export_cell("-1+1") == "'-1+1"
    assert sanitize_export_cell("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert sanitize_export_cell("Respuesta normal") == "Respuesta normal"


def test_single_column_csv_with_semicolon_not_truncated():
    csv_bytes = "Pregunta\n¿Usan MFA; y cómo se gestiona?\n".encode("utf-8")
    _, _, questions = parse_questionnaire_bytes(content=csv_bytes, filename="single.csv")
    assert questions == ["¿Usan MFA; y cómo se gestiona?"]
