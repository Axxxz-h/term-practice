import re

from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.domain.source_chunk import ParserErrorCode
from app.services.parsers.common import ParsedSourceUnit, buffer_bytes, failed_document_unit

_HEADING = re.compile(r"^(?:heading|标题)\s*(\d+)$", re.IGNORECASE)


def parse_docx(content: bytes) -> list[ParsedSourceUnit]:
    try:
        document = Document(buffer_bytes(content))
    except Exception:  # noqa: BLE001 - malformed office packages raise library-specific errors.
        return failed_document_unit()

    units: list[ParsedSourceUnit] = []
    heading_path: list[str] = []
    paragraph_number = 0
    table_number = 0
    for block in document.element.body.iterchildren():
        if isinstance(block, CT_P):
            paragraph_number += 1
            paragraph = Paragraph(block, document)
            text = paragraph.text.strip()
            style_name = paragraph.style.name if paragraph.style is not None else ""
            match = _HEADING.match(style_name)
            if match and text:
                level = max(1, int(match.group(1)))
                heading_path = heading_path[: level - 1] + [text]

            xml = paragraph._p.xml
            errors: list[str] = []
            if "<w:drawing" in xml or "<v:imagedata" in xml:
                errors.append(ParserErrorCode.UNREADABLE_IMAGE.value)
            if "<m:oMath" in xml or "<m:oMathPara" in xml:
                errors.append(ParserErrorCode.UNREADABLE_FORMULA.value)
            if not text and not errors:
                continue
            units.append(
                ParsedSourceUnit(
                    unit_key=f"paragraph:{paragraph_number}",
                    text=text,
                    location={"paragraph": paragraph_number, "heading_path": list(heading_path)},
                    status="parsed" if text and not errors else "needs_confirmation",
                    error_codes=tuple(errors),
                )
            )
        elif isinstance(block, CT_Tbl):
            table_number += 1
            table = Table(block, document)
            for row_number, row in enumerate(table.rows, start=1):
                seen_cells: set[int] = set()
                for cell_number, cell in enumerate(row.cells, start=1):
                    cell_identity = id(cell._tc)
                    if cell_identity in seen_cells:
                        continue
                    seen_cells.add(cell_identity)
                    text = "\n".join(paragraph.text.strip() for paragraph in cell.paragraphs if paragraph.text.strip())
                    xml = cell._tc.xml
                    errors: list[str] = []
                    if "<w:drawing" in xml or "<v:imagedata" in xml:
                        errors.append(ParserErrorCode.UNREADABLE_IMAGE.value)
                    if "<m:oMath" in xml or "<m:oMathPara" in xml:
                        errors.append(ParserErrorCode.UNREADABLE_FORMULA.value)
                    if not text and not errors:
                        continue
                    units.append(
                        ParsedSourceUnit(
                            unit_key=f"table:{table_number}:row:{row_number}:cell:{cell_number}",
                            text=text,
                            location={
                                "table": table_number,
                                "row": row_number,
                                "cell": cell_number,
                                "heading_path": list(heading_path),
                            },
                            status="parsed" if text and not errors else "needs_confirmation",
                            error_codes=tuple(errors),
                        )
                    )
    return units or [
        ParsedSourceUnit(
            unit_key="document",
            text="",
            location={"document": True},
            status="needs_confirmation",
            error_codes=(ParserErrorCode.EMPTY_SOURCE.value,),
        )
    ]
