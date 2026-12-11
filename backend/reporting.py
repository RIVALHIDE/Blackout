import io
from html import escape

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def percent(value):
    return "Unavailable" if value is None else f"{value:.1%}"


def pdf_report(dataset, run=None):
    output = io.BytesIO()
    styles = getSampleStyleSheet()
    styles["Title"].alignment = 0
    styles["Title"].fontSize = 24
    styles["Title"].leading = 27
    styles["BodyText"].spaceAfter = 6
    styles["BodyText"].splitLongWords = True
    story = []

    def text(value, style="BodyText"):
        story.append(Paragraph(escape(str(value)), styles[style]))

    def section(title):
        story.append(Spacer(1, 10))
        text(title, "Heading2")

    def table(headers, rows):
        data = [headers, *rows]
        data = [[Paragraph(escape(str(cell)[:800]), styles["BodyText"]) for cell in row] for row in data]
        component = Table(data, colWidths=[468 / len(headers)] * len(headers), repeatRows=1, hAlign="LEFT")
        component.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6e5df")),
            ("LINEABOVE", (0, 0), (-1, 0), 1, colors.black),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#d6d4ce")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(component)

    def footer(canvas, document):
        canvas.setFont("Courier", 9)
        canvas.drawString(72, 40, "BLACKOUT SHIELD / CONFIDENTIAL")
        canvas.drawRightString(540, 40, str(document.page))

    title = "Final privacy and utility audit" if run else "Initial privacy assessment"
    text(f"BLACKOUT / {'REPORT 02' if run else 'REPORT 01'}")
    text(title, "Title")
    text(dataset["filename"])
    text(f"{dataset['id']} / {dataset['source']} / {dataset['rows']:,} source records")
    text(f"SHA-256 {dataset['fingerprint']}")
    text(f"Purpose: {dataset['purpose']} · Release context: {dataset['context']}")
    if run:
        text(f"Run {run['id']} / {run['created_at']}")
        section("Release validation")
        table(["Requirement", "Result"], [[item["label"], "Pass" if item["passed"] else "Fail"] for item in run["checks"]])
        section("Protection and transformation audit")
        text(f"Method: {run['parameters'].get('method', 'fixed')}. Retained {run['output_rows']:,} records and suppressed {run['suppressed_rows']:,}.")
        table(["Column", "Action", "Changed cells"], [[item["column"], item["action"], item["changed_cells"]] for item in run["actions"]])
        if run.get("events"):
            section("Execution history")
            table(["Time UTC", "Stage"], [[item["recorded_at"], item["stage"]] for item in run["events"]])
        if run.get("optimization"):
            section("Candidate comparison")
            table(["Configuration", "Risk", "Validation F1", "Result"], [
                [item["label"], percent(item["risk"]), percent(item["validation_f1"]),
                 "Selected" if item["id"] == run["optimization"]["selected_id"] else "Valid" if item["passed"] else "Rejected"]
                for item in run["optimization"]["candidates"]
            ])
        if run.get("utility"):
            utility = run["utility"]
            section("ML utility")
            text(f"Target: {utility['target']} / Model: {utility['model']} / Seed: {utility['seed']}")
            if utility["status"] == "measured":
                text(f"Both models evaluated on {utility['test_rows']:,} held-out records. F1 retained: {percent(utility['f1_retention'])}.")
                table(["Metric", "Baseline", "Protected"], [
                    [key.replace("_", " ").upper(), percent(value), percent(utility["protected"][key])]
                    for key, value in utility["original"].items()
                ])
            else:
                text(utility["reason"])
    else:
        section("Dataset quality and classifications")
        text(f"{dataset['duplicate_rows']:,} duplicate rows. Classification {'confirmed' if dataset['confirmed'] else 'requires review'}.")
        table(["Column", "Role", "Distinct", "Missing"], [
            [item["name"], item["role"], item["distinct"], item["missing"]] for item in dataset["columns"]
        ])
        section("Privacy findings")
        for item in dataset["assessment"]["findings"]:
            text(f"{item['severity'].upper()} / {item['title']}")
            text(item["detail"])

    section("Privacy measurements")
    baseline = dataset["assessment"]
    measured = (run["metrics"] or {}) if run else baseline
    values = [
        ["Average matching risk", percent(baseline["average_risk"]), percent(measured.get("average_risk"))],
        ["Maximum matching risk", percent(baseline["maximum_risk"]), percent(measured.get("maximum_risk"))],
        ["Unique fraction", percent(baseline["unique_fraction"]), percent(measured.get("unique_fraction"))],
        ["Minimum K", baseline["minimum_k"] or "Unavailable", measured.get("minimum_k") or "Unavailable"],
    ]
    if run:
        table(["Metric", "Baseline", "Protected"], values)
    else:
        table(["Metric", "Baseline"], [row[:2] for row in values])
    if measured.get("disclosure"):
        table(["Sensitive attribute", "Minimum L", "Maximum T"], [
            [item["column"], item["minimum_l"], percent(item["maximum_t"])] for item in measured["disclosure"]
        ])
    section("Assessment assumptions")
    text("Matching risks are calculated within this dataset using the selected quasi-identifiers. T compares each equivalence class with the overall retained distribution. External linkage and destination access controls require separate review.")
    SimpleDocTemplate(output, title=title, pageCompression=1).build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
