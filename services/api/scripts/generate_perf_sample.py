"""Create a balanced 31-question performance run manifest and summarize its results."""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path
from uuid import uuid4

from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas

COURSE_TYPES = ("concept", "calculation", "case")
FIXTURE_ROOT = Path("services/api/tests/fixtures/courses")
REQUIRED_COLUMNS = {
    "request_id",
    "course_type",
    "material_artifact",
    "material_pages",
    "outcome",
    "elapsed_seconds",
    "manual_cancelled",
}
VALID_OUTCOMES = {"success", "failed", "timeout"}
TIME_LIMIT_SECONDS = 300
MINIMUM_REQUESTS = 100
MINIMUM_PER_TYPE = 30


def create_manifest(path: Path, count: int) -> dict[str, int]:
    if count < MINIMUM_REQUESTS:
        raise ValueError(f"请求数至少为 {MINIMUM_REQUESTS}。")
    counts = {
        course_type: count // len(COURSE_TYPES) + int(index < count % len(COURSE_TYPES))
        for index, course_type in enumerate(COURSE_TYPES)
    }
    if any(value < MINIMUM_PER_TYPE for value in counts.values()):
        raise ValueError(f"每类课程至少需要 {MINIMUM_PER_TYPE} 个请求。")

    path.parent.mkdir(parents=True, exist_ok=True)
    fixture_metadata = {
        course_type: read_fixture_metadata(FIXTURE_ROOT / f"{course_type}.json")
        for course_type in COURSE_TYPES
    }
    material_paths = generate_performance_materials(path.parent / "materials")
    columns = [
        "request_id",
        "course_type",
        "fixture_path",
        "fixture_category",
        "fixture_units",
        "fixture_text_characters",
        "material_artifact",
        "material_pages",
        "blueprint_questions",
        "blueprint_score",
        "outcome",
        "elapsed_seconds",
        "manual_cancelled",
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for course_type, amount in counts.items():
            for _ in range(amount):
                writer.writerow(
                    {
                        "request_id": str(uuid4()),
                        "course_type": course_type,
                        "fixture_path": str(FIXTURE_ROOT / f"{course_type}.json"),
                        **fixture_metadata[course_type],
                        "material_artifact": str(material_paths[course_type].resolve()),
                        "material_pages": 100,
                        "blueprint_questions": 31,
                        "blueprint_score": 100,
                        "outcome": "",
                        "elapsed_seconds": "",
                        "manual_cancelled": "false",
                    }
                )
    return counts


def generate_performance_materials(output_dir: Path) -> dict[str, Path]:
    """Create one deterministic, original, fully readable 100-page PDF per course type."""
    output_dir.mkdir(parents=True, exist_ok=True)
    font_name = "STSong-Light"
    if font_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(font_name))

    paths: dict[str, Path] = {}
    for course_type in COURSE_TYPES:
        fixture_path = FIXTURE_ROOT / f"{course_type}.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        category = fixture.get("category") if isinstance(fixture, dict) else None
        materials = fixture.get("materials") if isinstance(fixture, dict) else None
        source_texts = [
            unit["text"]
            for material in materials or []
            if isinstance(material, dict) and isinstance(material.get("units"), list)
            for unit in material["units"]
            if isinstance(unit, dict) and isinstance(unit.get("text"), str)
        ]
        if category != course_type or not source_texts:
            raise ValueError(f"无法从课程 fixture 生成性能 PDF：{fixture_path}。")

        path = output_dir / f"{course_type}-100-pages.pdf"
        pdf = Canvas(str(path), pagesize=A4, pageCompression=1)
        page_width, page_height = A4
        pdf.setTitle(f"{fixture['title']}：合成性能负载（100 页）")
        pdf.setAuthor("期末练场自编性能夹具")
        for page_number in range(1, 101):
            page_lines = [
                f"{fixture['title']}：自编性能材料",
                f"第 {page_number} 页 / 共 100 页；本文件仅用于性能负载测试，不代表课程内容质量样本。",
            ]
            for paragraph_number in range(6):
                source = source_texts[(page_number + paragraph_number) % len(source_texts)]
                page_lines.extend(
                    [
                        f"本页第 {paragraph_number + 1} 段，复核材料中的定义、条件和适用范围。",
                        f"材料摘录：{source}",
                        "练习时应以材料中可核对的文字为依据；未给出的事实应记录为资料缺口。",
                    ]
                )

            pdf.setFont(font_name, 10)
            y = page_height - 42
            for line in page_lines:
                wrapped = [line[index : index + 32] for index in range(0, len(line), 32)] or [""]
                for part in wrapped:
                    pdf.drawString(40, y, part)
                    y -= 15
            pdf.setFont(font_name, 9)
            pdf.drawRightString(page_width - 40, 24, str(page_number))
            pdf.showPage()
        pdf.save()
        verify_material_pdf(path)
        paths[course_type] = path
    return paths


def read_fixture_metadata(path: Path) -> dict[str, str | int]:
    try:
        fixture = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ValueError(f"找不到合成课程 fixture：{path}。") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"fixture JSON 无法解析：{path}。") from error
    category = fixture.get("category") if isinstance(fixture, dict) else None
    materials = fixture.get("materials") if isinstance(fixture, dict) else None
    if not isinstance(category, str) or not category.strip() or not isinstance(materials, list):
        raise ValueError(f"fixture 必须包含 category 和 materials 数组：{path}。")
    if category.strip() != path.stem:
        raise ValueError(f"fixture category 必须与课程类型 {path.stem} 一致：{path}。")
    units = [
        unit
        for material in materials
        if isinstance(material, dict) and isinstance(material.get("units"), list)
        for unit in material["units"]
        if isinstance(unit, dict)
    ]
    if not units or any(not isinstance(unit.get("text"), str) for unit in units):
        raise ValueError(f"fixture 必须包含带 text 的材料单元：{path}。")
    return {
        "fixture_category": category.strip(),
        "fixture_units": len(units),
        "fixture_text_characters": sum(len(unit["text"]) for unit in units),
    }


def summarize_results(
    path: Path,
    *,
    model: str,
    configuration: str,
    concurrency: str,
    network_conditions: str,
) -> dict:
    if any(
        not value.strip()
        for value in (model, configuration, concurrency, network_conditions)
    ):
        raise ValueError("模型、配置、并发量和网络条件都必须记录。")
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"结果 CSV 缺少列：{', '.join(sorted(missing))}。")
        rows = list(reader)

    if not rows:
        raise ValueError("结果 CSV 为空。")
    seen_ids: set[str] = set()
    normalized: list[dict] = []
    verified_materials: dict[str, int] = {}
    for line_number, row in enumerate(rows, start=2):
        request_id = (row.get("request_id") or "").strip()
        course_type = (row.get("course_type") or "").strip().lower()
        outcome = (row.get("outcome") or "").strip().lower()
        if not request_id:
            raise ValueError(f"第 {line_number} 行缺少 request_id。")
        if request_id in seen_ids:
            raise ValueError(f"request_id 重复：{request_id}。")
        seen_ids.add(request_id)
        if course_type not in COURSE_TYPES:
            raise ValueError(f"第 {line_number} 行 course_type 无效：{course_type}。")
        if (row.get("manual_cancelled") or "").strip().lower() not in {"false", "0", "no"}:
            raise ValueError("性能样本不得人工取消；请修复执行流程后重新运行。")
        material_artifact = (row.get("material_artifact") or "").strip()
        if not material_artifact:
            raise ValueError(f"第 {line_number} 行缺少 100 页材料 PDF 路径。")
        if material_artifact not in verified_materials:
            verified_materials[material_artifact] = verify_material_pdf(Path(material_artifact))
        try:
            declared_pages = int(row.get("material_pages") or "")
        except ValueError as error:
            raise ValueError(f"第 {line_number} 行 material_pages 必须为 100。") from error
        if declared_pages != 100 or verified_materials[material_artifact] != 100:
            raise ValueError(f"第 {line_number} 行材料必须是恰好 100 页且每页可读的 PDF。")
        if outcome not in VALID_OUTCOMES:
            raise ValueError(f"第 {line_number} 行 outcome 必须为 success、failed 或 timeout。")

        raw_elapsed = (row.get("elapsed_seconds") or "").strip()
        elapsed: float | None = None
        if raw_elapsed:
            try:
                elapsed = float(raw_elapsed)
            except ValueError as error:
                raise ValueError(f"第 {line_number} 行 elapsed_seconds 不是数字。") from error
            if not math.isfinite(elapsed) or elapsed < 0:
                raise ValueError(f"第 {line_number} 行 elapsed_seconds 必须是有限的非负数字。")
        if outcome == "success" and elapsed is None:
            raise ValueError(f"第 {line_number} 行成功请求必须记录耗时。")
        normalized.append(
            {
                "request_id": request_id,
                "course_type": course_type,
                "outcome": outcome,
                "elapsed_seconds": elapsed,
                "material_artifact": material_artifact,
            }
        )

    type_counts = Counter(row["course_type"] for row in normalized)
    valid_sample_size = len(normalized) >= MINIMUM_REQUESTS and all(
        type_counts[course_type] >= MINIMUM_PER_TYPE for course_type in COURSE_TYPES
    )
    timely = [
        row
        for row in normalized
        if row["outcome"] == "success" and row["elapsed_seconds"] <= TIME_LIMIT_SECONDS
    ]
    denominator = len(normalized)
    timely_rate = len(timely) / denominator
    course_breakdown = {}
    for course_type in COURSE_TYPES:
        samples = [row for row in normalized if row["course_type"] == course_type]
        timely_count = sum(
            row["outcome"] == "success" and row["elapsed_seconds"] <= TIME_LIMIT_SECONDS
            for row in samples
        )
        course_breakdown[course_type] = {
            "requests": len(samples),
            "timely_complete": timely_count,
            "failed_or_timeout": sum(row["outcome"] != "success" for row in samples),
            "over_300_seconds": sum(
                row["outcome"] == "success" and row["elapsed_seconds"] > TIME_LIMIT_SECONDS
                for row in samples
            ),
            "timely_rate": timely_count / len(samples) if samples else None,
        }

    return {
        "sample_eligible": valid_sample_size,
        "performance_goal_passed": valid_sample_size and timely_rate >= 0.95,
        "requests": denominator,
        "minimum_requests": MINIMUM_REQUESTS,
        "minimum_per_course_type": MINIMUM_PER_TYPE,
        "requests_by_course_type": dict(type_counts),
        "material_artifacts": sorted(verified_materials),
        "verified_material_pages": 100,
        "timely_complete": len(timely),
        "failed_or_timeout": sum(row["outcome"] != "success" for row in normalized),
        "successful_over_300_seconds": sum(
            row["outcome"] == "success" and row["elapsed_seconds"] > TIME_LIMIT_SECONDS
            for row in normalized
        ),
        "timely_rate": timely_rate,
        "target_timely_rate": 0.95,
        "time_limit_seconds": TIME_LIMIT_SECONDS,
        "course_breakdown": course_breakdown,
        "environment": {
            "model": model,
            "configuration": configuration,
            "concurrency": concurrency,
            "network_conditions": network_conditions,
        },
        "timing_scope": "server accepted request to a complete paper ready to answer; includes queueing and up to two targeted retries; excludes student and manual-review waiting",
    }


def verify_material_pdf(path: Path) -> int:
    if not path.is_file():
        raise ValueError(f"找不到性能测试材料 PDF：{path}。")
    try:
        reader = PdfReader(str(path))
        page_count = len(reader.pages)
        unreadable = [
            index + 1
            for index, page in enumerate(reader.pages)
            if not (page.extract_text() or "").strip()
        ]
    except Exception as error:
        raise ValueError(f"无法读取性能测试材料 PDF：{path}。") from error
    if page_count != 100:
        raise ValueError(f"性能测试材料必须恰好 100 页，当前 {page_count} 页：{path}。")
    if unreadable:
        raise ValueError(f"性能测试材料包含不可读页面 {unreadable[:10]}：{path}。")
    return page_count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    plan_parser = subparsers.add_parser("plan", help="write a balanced request manifest")
    plan_parser.add_argument("--output", type=Path, required=True)
    plan_parser.add_argument("--count", type=int, default=MINIMUM_REQUESTS)

    report_parser = subparsers.add_parser("report", help="summarize measured requests from CSV")
    report_parser.add_argument("--input", type=Path, required=True)
    report_parser.add_argument("--output", type=Path)
    report_parser.add_argument("--model", required=True)
    report_parser.add_argument("--configuration", required=True)
    report_parser.add_argument("--concurrency", required=True)
    report_parser.add_argument("--network-conditions", required=True)
    args = parser.parse_args()

    try:
        if args.command == "plan":
            summary = {
                "manifest": str(args.output),
                "requests_by_course_type": create_manifest(args.output, args.count),
            }
        else:
            summary = summarize_results(
                args.input,
                model=args.model,
                configuration=args.configuration,
                concurrency=args.concurrency,
                network_conditions=args.network_conditions,
            )
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(
                    json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
