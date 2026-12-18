import csv
import json
from pathlib import Path

import pytest
from reportlab.pdfgen.canvas import Canvas

from scripts import generate_perf_sample


def _write_fixture(path, category):
    path.write_text(
        json.dumps(
            {
                "category": category,
                "title": f"Synthetic {category} course",
                "materials": [
                    {"units": [{"text": "synthetic source text"}, {"text": "second unit"}]}
                ],
            }
        ),
        encoding="utf-8",
    )


def test_manifest_balances_course_types_and_records_fixture_metadata(tmp_path, monkeypatch):
    fixture_root = tmp_path / "fixtures"
    fixture_root.mkdir()
    for category in generate_perf_sample.COURSE_TYPES:
        _write_fixture(fixture_root / f"{category}.json", category)
    monkeypatch.setattr(generate_perf_sample, "FIXTURE_ROOT", fixture_root)

    manifest_path = tmp_path / "requests.csv"
    counts = generate_perf_sample.create_manifest(manifest_path, 100)

    assert counts == {"concept": 34, "calculation": 33, "case": 33}
    with manifest_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 100
    assert {row["fixture_units"] for row in rows} == {"2"}
    assert {row["material_pages"] for row in rows} == {"100"}
    assert len({row["material_artifact"] for row in rows}) == 3
    for artifact in {row["material_artifact"] for row in rows}:
        assert generate_perf_sample.verify_material_pdf(Path(artifact)) == 100
    assert {row["blueprint_questions"] for row in rows} == {"31"}


def test_fixture_category_must_match_its_manifest_assignment(tmp_path):
    fixture = tmp_path / "concept.json"
    _write_fixture(fixture, "case")

    with pytest.raises(ValueError, match="category 必须与课程类型 concept 一致"):
        generate_perf_sample.read_fixture_metadata(fixture)


def _write_100_page_pdf(path):
    pdf = Canvas(str(path))
    for page_number in range(1, 101):
        pdf.drawString(48, 740, f"Synthetic course material page {page_number}.")
        pdf.showPage()
    pdf.save()


def test_performance_summary_rejects_non_100_page_material(tmp_path):
    material_path = tmp_path / "too-short.pdf"
    pdf = Canvas(str(material_path))
    pdf.drawString(48, 740, "Readable but not 100 pages.")
    pdf.save()

    with pytest.raises(ValueError, match="恰好 100 页"):
        generate_perf_sample.verify_material_pdf(material_path)


def test_performance_summary_keeps_failed_requests_in_the_denominator(tmp_path):
    results_path = tmp_path / "results.csv"
    material_path = tmp_path / "readable-100-pages.pdf"
    _write_100_page_pdf(material_path)
    fields = [
        "request_id",
        "course_type",
        "material_artifact",
        "material_pages",
        "outcome",
        "elapsed_seconds",
        "manual_cancelled",
    ]
    counts = {"concept": 34, "calculation": 33, "case": 33}
    with results_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        request_number = 0
        for course_type, amount in counts.items():
            for _ in range(amount):
                request_number += 1
                timely = request_number <= 95
                writer.writerow(
                    {
                        "request_id": str(request_number),
                        "course_type": course_type,
                        "material_artifact": str(material_path),
                        "material_pages": "100",
                        "outcome": "success" if timely else "timeout",
                        "elapsed_seconds": "299" if timely else "",
                        "manual_cancelled": "false",
                    }
                )

    summary = generate_perf_sample.summarize_results(
        results_path,
        model="fake-provider",
        configuration="test-v1",
        concurrency="1",
        network_conditions="local",
    )

    assert summary["requests"] == 100
    assert summary["failed_or_timeout"] == 5
    assert summary["timely_rate"] == 0.95
    assert summary["performance_goal_passed"] is True
    assert summary["verified_material_pages"] == 100


def test_performance_summary_rejects_manual_cancellation(tmp_path):
    results_path = tmp_path / "results.csv"
    fields = [
        "request_id",
        "course_type",
        "material_artifact",
        "material_pages",
        "outcome",
        "elapsed_seconds",
        "manual_cancelled",
    ]
    with results_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow(
            {
                "request_id": "1",
                "course_type": "concept",
                "material_artifact": "",
                "material_pages": "100",
                "outcome": "timeout",
                "elapsed_seconds": "",
                "manual_cancelled": "true",
            }
        )

    with pytest.raises(ValueError, match="不得人工取消"):
        generate_perf_sample.summarize_results(
            results_path,
            model="fake-provider",
            configuration="test-v1",
            concurrency="1",
            network_conditions="local",
        )
