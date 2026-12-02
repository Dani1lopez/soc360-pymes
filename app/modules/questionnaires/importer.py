"""Safe XLSX and CSV questionnaire importer (2 MB / 500 rows max)."""

from __future__ import annotations

import csv
import io
import zipfile

from fastapi import HTTPException, status
from openpyxl import DEFUSEDXML, load_workbook

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_UNCOMPRESSED_XLSX_BYTES = 20 * 1024 * 1024
MAX_SCAN_ROWS = 2000
MAX_QUESTIONS = 500
MAX_QUESTION_CHARS = 2000

_HEADER_HINTS = (
    "pregunta",
    "question",
    "requisito",
    "control",
    "item",
    "consulta",
    "descripcion",
    "description",
)


def sanitize_export_cell(value: str) -> str:
    """Neutralize spreadsheet formula injection (=, +, -, @, tab, CR, LF) on export."""
    if not value:
        return value
    stripped = value.lstrip(" \t\r\n")
    if value[0] in ("=", "+", "-", "@", "\t", "\r", "\n") or (
        stripped and stripped[0] in ("=", "+", "-", "@")
    ):
        return "'" + value
    return value


def _clean_cell_text(raw: object, *, is_xlsx: bool = False) -> str:
    if raw is None:
        return ""
    text = str(raw).strip()
    if not text:
        return ""
    if is_xlsx and text.startswith("="):
        # Formulas must never be evaluated or treated as question text.
        return ""
    return text[:MAX_QUESTION_CHARS]


def _pick_question_column(
    headers: list[str],
    rows: list[list[str]],
    requested_column: str | None,
) -> int:
    if requested_column:
        target = requested_column.strip().lower()
        for idx, h in enumerate(headers):
            if h.strip().lower() == target:
                return idx
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Columna '{requested_column}' no encontrada en el archivo",
        )

    for idx, h in enumerate(headers):
        norm = h.strip().lower()
        if any(hint in norm for hint in _HEADER_HINTS):
            return idx

    # Heuristic fallback: pick the column with the longest average non-empty text.
    best_idx = 0
    best_score = -1.0
    for col in range(len(headers)):
        lengths = [len(r[col]) for r in rows if col < len(r) and r[col]]
        avg = (sum(lengths) / len(lengths)) if lengths else 0.0
        if avg > best_score:
            best_score = avg
            best_idx = col
    return best_idx


def parse_questionnaire_bytes(
    *,
    content: bytes,
    filename: str,
    question_column: str | None = None,
) -> tuple[str, str, list[str]]:
    """Parse XLSX or CSV bytes into (source_format, resolved_column_name, questions)."""
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El archivo está vacío",
        )
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="El archivo supera el límite máximo de 2 MB",
        )

    lower_name = (filename or "").lower()
    if lower_name.endswith(".xlsx"):
        source_format = "xlsx"
        questions, resolved_col = _parse_xlsx(content, question_column)
    elif lower_name.endswith(".csv"):
        source_format = "csv"
        questions, resolved_col = _parse_csv(content, question_column)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Formato no soportado. Solo se admiten archivos .xlsx o .csv",
        )

    if not questions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se encontraron preguntas válidas en el archivo",
        )
    if len(questions) > MAX_QUESTIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"El cuestionario supera el máximo de {MAX_QUESTIONS} preguntas",
        )
    return source_format, resolved_col, questions


def _parse_xlsx(content: bytes, question_column: str | None) -> tuple[list[str], str]:
    if not DEFUSEDXML:
        raise RuntimeError("defusedxml is required for safe XLSX parsing")
    if not zipfile.is_zipfile(io.BytesIO(content)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Archivo XLSX inválido o corrupto",
        )
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            total_uncompressed = 0
            for info in zf.infolist():
                with zf.open(info, "r") as member:
                    while True:
                        chunk = member.read(65536)
                        if not chunk:
                            break
                        total_uncompressed += len(chunk)
                        if total_uncompressed > MAX_UNCOMPRESSED_XLSX_BYTES:
                            raise HTTPException(
                                status_code=status.HTTP_400_BAD_REQUEST,
                                detail="Archivo XLSX excede el tamaño descomprimido permitido",
                            )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Archivo XLSX inválido o corrupto",
        )
    try:
        wb = load_workbook(
            io.BytesIO(content),
            read_only=True,
            data_only=True,
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se pudo leer el archivo XLSX",
        )
    try:
        ws = wb.active
        if ws is None:
            return [], "pregunta"
        raw_rows: list[list[str]] = []
        for row in ws.iter_rows(values_only=True):
            cleaned = [_clean_cell_text(cell, is_xlsx=True) for cell in row[:25]]
            if any(cleaned):
                raw_rows.append(cleaned)
                if len(raw_rows) > MAX_SCAN_ROWS:
                    break
    finally:
        wb.close()

    if len(raw_rows) < 2:
        return [], "pregunta"
    headers = raw_rows[0]
    data_rows = raw_rows[1:]
    col_idx = _pick_question_column(headers, data_rows, question_column)
    resolved_col = headers[col_idx] if col_idx < len(headers) and headers[col_idx] else f"col_{col_idx + 1}"
    questions = [
        r[col_idx] for r in data_rows if col_idx < len(r) and r[col_idx]
    ]
    return questions, resolved_col


def _decode_csv_bytes(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="No se pudo decodificar el archivo CSV",
    )


def _parse_csv(content: bytes, question_column: str | None) -> tuple[list[str], str]:
    decoded = _decode_csv_bytes(content)
    lines = [ln for ln in decoded.splitlines() if ln.strip()]
    first_line = lines[0] if lines else ""
    if any(sep in first_line for sep in (",", ";", "\t")):
        sample = decoded[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            reader = csv.reader(io.StringIO(decoded), dialect=dialect)
        except csv.Error:
            reader = csv.reader(io.StringIO(decoded))
    else:
        reader = csv.reader(io.StringIO(decoded))
    raw_rows: list[list[str]] = []
    for row in reader:
        cleaned = [_clean_cell_text(cell, is_xlsx=False) for cell in row]
        if any(cleaned):
            raw_rows.append(cleaned)
            if len(raw_rows) > MAX_SCAN_ROWS:
                break

    if len(raw_rows) < 2:
        return [], "pregunta"
    headers = raw_rows[0]
    data_rows = raw_rows[1:]
    col_idx = _pick_question_column(headers, data_rows, question_column)
    resolved_col = headers[col_idx] if col_idx < len(headers) and headers[col_idx] else f"col_{col_idx + 1}"
    questions = [
        r[col_idx] for r in data_rows if col_idx < len(r) and r[col_idx]
    ]
    return questions, resolved_col
