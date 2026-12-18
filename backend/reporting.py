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
    section("Primary and foreign keys")
    if run and run.get("primary_key"):
        key = run["primary_key"]
        text(f"Primary key: {', '.join(key['columns'])}. Replacement keys issued for {key['retained_rows']:,} retained records.")
        text(f"Input uniqueness and completeness: {'Pass' if key['input_valid'] else 'Fail'}. "
             f"Released uniqueness and completeness: {'Pass' if key['output_valid'] else 'Fail'}. "
             f"Original key values replaced: {'Pass' if key['values_replaced'] else 'Fail'}.")
    elif run and "primary_key" not in run:
        text("Primary key preservation was unavailable for this run. Run protection again to validate a declared key.")
    elif not run and dataset.get("primary_key"):
        text(f"Declared primary key: {', '.join(dataset['primary_key'])}. Uniqueness and completeness validated during classification.")
    else:
        text("No primary key declared.")
    text("Foreign key references and retained joins are validated in related-table linkage releases.")
    section("Assessment assumptions")
    text("Matching risks are calculated within this dataset using the selected quasi-identifiers. T compares each equivalence class with the overall retained distribution. External linkage and destination access controls require separate review.")
    SimpleDocTemplate(output, title=title, pageCompression=1).build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()


def linkage_pdf(report):
    output = io.BytesIO()
    styles = getSampleStyleSheet()
    story = []

    def text(value, style="BodyText"):
        story.append(Paragraph(escape(str(value)), styles[style]))

    text("Blackout Shield / Linkage assessment", "Title")
    text(f"Target: {report['target']} · Reference: {report['reference']}")
    if report.get("automatic"):
        automatic = report["automatic"]
        text("Automatic detection and protection", "Heading2")
        for item in automatic["references"]:
            mapping = ", ".join(f"{pair['target']} → {pair['reference']}" for pair in item["mappings"]) or "No mapped columns"
            matches = item["joint_matches"] if item["joint_matches"] is not None else "Unavailable"
            text(f"{item['dataset']}: {item['status']}. {mapping}. Exact joint matches or joins: {matches}.")
            for identifier in item.get("identifiers", []):
                protected = identifier.get("protected_matches")
                text(f"Shared identifier {identifier['target']} → {identifier['reference']}: {identifier['matched_rows']:,} original matches."
                     + (f" {protected:,} protected matches." if protected is not None else ""))
        if automatic["status"] == "unassessed":
            text("Linkage risk unavailable. The protected release is blocked.")
            text(report["limitations"])
            SimpleDocTemplate(output, title="Linkage assessment").build(story)
            return output.getvalue()
        text(f"Selected policy: {automatic['selected_policy']}.")
        for candidate in automatic["candidates"]:
            text(f"{candidate['policy']}: {'Pass' if candidate['passed'] else 'Blocked'}. "
                 f"Risk above threshold {percent(candidate.get('risk'))}. Suppressed rows {candidate.get('suppressed', 'Unavailable')}.")
        if automatic.get("transformations"):
            for rule in automatic["transformations"]:
                setting = "collapse" if rule.get("collapse") else f"interval {rule['width']}" if rule.get("width") else f"prefix {rule['prefix']}" if rule.get("prefix") else "exact"
                text(f"{rule['column']}: {setting}.")
        if automatic.get("omitted_columns"):
            text(f"Assessment capacity exceeded for {', '.join(automatic['omitted_columns'])}. Release blocked.")
        text("Risk includes the full mapping and selected partial attribute combinations. Candidate matches are possible links, with identity confirmation restricted to synthetic ground truth.")
    if report.get("reference_results"):
        text("Each reference is compared independently. Combined risk uses the highest per-row risk across references.")
        for item in report["reference_results"]:
            text(f"{item['reference']} ({', '.join(item['columns'])}): {percent(item['baseline']['above_threshold_rate'])} above threshold before "
                 f"and {percent(item['protected']['above_threshold_rate'])} after.")
    text("Baseline and protected exposure", "Heading2")
    for label, key in (
        ("Original target", "baseline"), ("Protected target, original denominator", "protected"),
        ("Original scores for retained rows", "retained_baseline"), ("Protected retained rows", "retained_protected"),
    ):
        metrics = report[key]
        text(f"{label}: {metrics['unique']:,} unique, {metrics['ambiguous']:,} ambiguous, "
             f"{metrics['unmatched']:,} unmatched. Risk above threshold: {percent(metrics['above_threshold_rate'])}.")
    text(f"{report['suppressed']:,} rows suppressed. Risk threshold: {percent(report['threshold'])}.")
    if report["verified_unique"]:
        text(f"Unique matches confirmed against synthetic ground truth: "
             f"{report['verified_unique']['before']} before and {report['verified_unique']['after']} after.")
    if report.get("attacker_models"):
        text("Attacker assumptions", "Heading2")
        text("Prosecutor risk assumes the target is present and uses within-table class size. Journalist risk uses compatible candidates in the selected reference.")
        for label, result in report["attacker_models"].items():
            text(f"{label.capitalize()} risk above threshold: "
                 f"{percent(result['baseline']['above_threshold_rate'])} before and "
                 f"{percent(result['protected']['above_threshold_rate'])} after.")
    text("Utility and release validation", "Heading2")
    for query in report["query_error"]:
        text(f"{query['query']}: {query['before']:,} before and {query['after']:,} after "
             f"(absolute error {query['absolute_error']:,}).")
    utility = report["utility"]
    if utility and utility["status"] == "measured":
        text(f"Held-out accuracy: {percent(utility['original']['accuracy'])} before and "
             f"{percent(utility['protected']['accuracy'])} after.")
    elif utility:
        text(utility["reason"])
    for check in report["checks"]:
        text(f"{'PASS' if check['passed'] else 'FAIL'} / {check['label']}")
    if report.get("privacy_models"):
        text("Privacy model comparison", "Heading2")
        for model in report["privacy_models"]:
            if model["available"]:
                text(f"{model['label']}: {'passed' if model['passed'] else 'blocked'}, "
                     f"average matching risk {percent(model['risk'])}, suppression {model['suppression']:.1f}%.")
            else:
                text(f"{model['label']}: no sensitive attribute selected.")
    if report.get("dp_demo"):
        dp = report["dp_demo"]
        text(f"Synthetic noisy count: {dp['noisy']} versus {dp['original']}, absolute error {dp['absolute_error']}, epsilon {dp['epsilon']:.3f}.")
    text("Primary and foreign keys", "Heading2")
    text(report["key_validation"])
    if report["relationship"]:
        relation = report["relationship"]
        if relation.get("parent_key"):
            text(f"Parent key: {', '.join(relation['parent_key'])}. "
                 f"Child primary key: {', '.join(relation['child_primary_key'])}. "
                 f"Foreign key: {', '.join(relation['foreign_key'])}.")
        text(f"Parent-to-child joins: {relation['joined_before']:,} before and "
             f"{relation['joined_after']:,} after. Child rows omitted: {relation['omitted_visits']:,}.")
        if relation.get("key_only_child"):
            text("The child export contains only the declared keys.")
    text("Assessment limitations", "Heading2")
    text(report["limitations"])
    SimpleDocTemplate(output, title="Linkage assessment").build(story)
    return output.getvalue()
