#!/usr/bin/env python3
"""Compare LibreLane post-route timing across run directories or archived summaries (Python 3.9+)."""

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
from glob import glob
from html import escape
import json
import math
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

SUMMARY_SUFFIX = ".lltiming"
LEGACY_SUMMARY_SUFFIX = ".timing-run.json"
SUMMARY_FORMAT = "librelane-timing-scorecard"
SUMMARY_VERSION = 1

PROCESS = ("tt", "ff", "ss")
RC = ("nom", "min", "max")
CORNER = re.compile(r"^(nom|min|max)_(tt|ff|ss)(?:_|$)", re.I)
STEP = re.compile(r"^(\d+)-openroad-stapostpnr(?:-\d+)?$", re.I)
METRICS = (
    ("setup_ws", "Setup WS", "timing__setup__ws", "wns.max.rpt"),
    ("hold_ws", "Hold WS", "timing__hold__ws", "wns.min.rpt"),
    ("setup_tns", "Setup TNS", "timing__setup__tns", "tns.max.rpt"),
    ("hold_tns", "Hold TNS", "timing__hold__tns", "tns.min.rpt"),
    ("setup_r2r", "Setup R2R WS", "timing__setup_r2r__ws", None),
    ("hold_r2r", "Hold R2R WS", "timing__hold_r2r__ws", None),
)


def number(value):
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def report_value(path, corner):
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return None
    for line in lines:
        name, sep, value = line.partition(":")
        if sep and name.strip() == corner:
            return number(value.strip())
    return None


@dataclass
class Corner:
    name: str
    process: str
    rc: str
    values: dict = field(default_factory=dict)
    clamped: set = field(default_factory=set)

    @property
    def passes(self):
        setup, hold = (self.values[key] for key in ("setup_ws", "hold_ws"))
        if any(value is not None and value < 0 for value in (setup, hold)):
            return False
        if setup is None or hold is None:
            return None
        return True


@dataclass
class Run:
    root: Path
    rows: list
    notes: list
    utilization: float = None
    elapsed: float = None
    elapsed_source: str = ""
    config: dict = None
    config_source: Path = None
    config_kind: str = ""
    metrics: dict = field(default_factory=dict)

    @property
    def variants(self):
        return {rc: [row for row in self.rows if row.process == "tt" and row.rc == rc]
                for rc in RC}

    @property
    def worst(self):
        variants = self.variants
        typical = [row for rows in variants.values() for row in rows]
        if not all(variants.values()) or any(row.values["setup_ws"] is None for row in typical):
            return None
        return min(typical, key=lambda row: row.values["setup_ws"])

    def tt_sum(self, key):
        variants = self.variants
        typical = [row for rows in variants.values() for row in rows]
        if not all(variants.values()) or any(row.values[key] is None for row in typical):
            return None
        return math.fsum(row.values[key] for row in typical)

    @property
    def status(self):
        variants = self.variants
        if not all(variants.values()):
            return "incomplete", "Incomplete TT data"
        outcomes = [row.passes for rows in variants.values() for row in rows]
        if None in outcomes:
            return "incomplete", "Incomplete TT data"
        count = sum(outcomes)
        return ("pass" if count == len(outcomes) else "mixed" if count else "fail",
                f"{count}/{len(outcomes)} TT rows pass")


def runtime_seconds(path):
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    match = re.fullmatch(
        r"(?:runtime:\s*)?(?:(\d+) days?,\s*)?(\d+):(\d{2}):(\d{2}(?:\.\d+)?)",
        raw, re.I,
    )
    if match:
        days, hours, minutes, seconds = match.groups()
        return 86400 * int(days or 0) + 3600 * int(hours) + 60 * int(minutes) + float(seconds)
    value = number(re.sub(r"(?:\s*(?:s|seconds))$", "", raw, flags=re.I))
    return value if value is not None and value >= 0 else None


def elapsed_time(root, metrics):
    for key in ("flow__runtime__seconds", "flow__elapsed__seconds"):
        value = number(metrics.get(key))
        if value is not None and value >= 0:
            return value, f"Final metric {key}"
    value = runtime_seconds(root / "runtime.txt")
    if value is not None:
        return value, "Run-level runtime.txt"
    steps = [p for p in root.iterdir() if p.is_dir() and re.match(r"^\d+-", p.name)]
    durations = [runtime_seconds(step / "runtime.txt") for step in steps]
    saved = [value for value in durations if value is not None]
    if not saved:
        return None, ""
    return math.fsum(saved), f"Sum of {len(saved)}/{len(steps)} top-level step runtimes (estimate)"


def load_config(root, notes):
    for kind, path in (
        ("resolved", root / "resolved.json"),
        ("source", root.parent / "src" / f"{root.name}.json"),
        ("source", root.parent.parent / "src" / f"{root.name}.json"),
    ):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("expected a JSON object")
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as error:
            notes.append(f"Could not read config {path.name}: {error}")
            continue
        return data, path, kind
    return None, None, ""


def load_run(root):
    notes = []
    if not root.is_dir():
        return Run(root, [], ["Run directory is missing or inaccessible."])

    try:
        metrics = json.loads((root / "final/metrics.json").read_text(encoding="utf-8"))
        if not isinstance(metrics, dict):
            raise ValueError("expected a JSON object")
    except (OSError, ValueError) as error:
        metrics = {}
        notes.append(f"Final metrics unavailable ({error}).")

    steps = [(int(match[1]), item) for item in root.iterdir() if item.is_dir()
             if (match := STEP.fullmatch(item.name))]
    reports = {}
    for _, step in sorted(steps, reverse=True):
        reports = {path.name: path for path in step.iterdir()
                   if path.is_dir() and CORNER.match(path.name)}
        if reports:
            notes.append(f"Report fallback: {step.name}")
            break

    names = set(reports)
    timing_keys = {metric for _, _, metric, _ in METRICS}
    timing_keys.update(("timing__setup__wns", "timing__hold__wns"))
    for key in metrics:
        metric, separator, corner = key.partition("__corner:")
        if separator and metric in timing_keys:
            names.add(corner)

    rows = []
    unknown = []
    for name in sorted(names):
        match = CORNER.match(name)
        if not match:
            unknown.append(name)
            continue
        rc, process = (value.lower() for value in match.groups())
        row = Corner(name, process, rc)
        for key, _, metric, report in METRICS:
            value = number(metrics.get(f"{metric}__corner:{name}"))
            if value is None:
                if key in ("setup_ws", "hold_ws"):
                    value = number(metrics.get(f"{metric[:-2]}wns__corner:{name}"))
                if value is None and report and name in reports:
                    value = report_value(reports[name] / report, name)
                if value == 0 and key in ("setup_ws", "hold_ws"):
                    row.clamped.add(key)
            row.values[key] = value
        rows.append(row)
    if unknown:
        notes.append("Unrecognised corner names omitted: " + ", ".join(unknown))
    rows.sort(key=lambda row: (PROCESS.index(row.process), RC.index(row.rc), row.name))
    return Run(root, rows, notes, number(metrics.get("design__instance__utilization")),
               *elapsed_time(root, metrics), *load_config(root, notes), metrics)


def summary_path(root):
    return root.with_name(root.name + SUMMARY_SUFFIX)


def save_summary(run):
    path = summary_path(run.root)
    data = {
        "format": SUMMARY_FORMAT,
        "version": SUMMARY_VERSION,
        "run_tag": run.root.name,
        "original_run_path": str(run.root),
        "captured_utc": datetime.now(timezone.utc).isoformat(),
        "timing_unit": "ns",
        "corners": [
            {"name": row.name, "values": row.values, "clamped_wns": sorted(row.clamped)}
            for row in run.rows
        ],
        "utilization": run.utilization,
        "elapsed_seconds": run.elapsed,
        "elapsed_source": run.elapsed_source,
        "notes": run.notes,
        "config": run.config,
        "config_source": str(run.config_source) if run.config_source else None,
        "config_kind": run.config_kind,
        "final_metrics": run.metrics,
    }
    temp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def load_summary(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("format") != SUMMARY_FORMAT
            or data.get("version") != SUMMARY_VERSION or data.get("timing_unit") != "ns"):
        raise ValueError("unsupported timing summary format, version or unit")
    tag = data["run_tag"]
    if not isinstance(tag, str) or tag in ("", ".", "..") or "/" in tag or "\\" in tag:
        raise ValueError("invalid run tag in timing summary")
    rows = []
    for entry in data["corners"]:
        name = entry["name"]
        match = CORNER.match(name)
        if not match:
            raise ValueError(f"invalid timing corner: {name}")
        rc, process = (value.lower() for value in match.groups())
        values = {key: number(entry["values"].get(key)) for key, *_ in METRICS}
        rows.append(Corner(name, process, rc, values, set(entry.get("clamped_wns", ()))))
    rows.sort(key=lambda row: (PROCESS.index(row.process), RC.index(row.rc), row.name))
    source = data.get("config_source")
    return Run(path.parent / tag, rows, [f"Archived summary: {path.name}", *data.get("notes", [])],
               number(data.get("utilization")), number(data.get("elapsed_seconds")),
               data.get("elapsed_source", ""), data.get("config"),
               Path(source) if source else None, data.get("config_kind", ""),
               data.get("final_metrics", {}))


def cell(row, key):
    value = row.values[key]
    if value is None:
        return '<td class="missing">—</td>'
    marker = '<sup title="WNS fallback. Actual slack is nonnegative.">†</sup>' if key in row.clamped else ""
    style = ' class="negative"' if value < 0 else ""
    return f"<td{style}>{value:+.3f}{marker}</td>"


def summary_cell(value, lower_bound=False):
    if value is None:
        return '<td class="missing">—</td>'
    style = ' class="negative"' if value < 0 else ""
    prefix = "≥" if lower_bound else ""
    return f"<td{style}>{prefix}{value:+.3f}</td>"


def config_value(config, key):
    if key not in config:
        return "(unset)"
    return json.dumps(config[key], ensure_ascii=False, sort_keys=True)


def config_details(run, runs):
    if run.config is None:
        return "No config found", ""
    peers = [other for other in runs if other is not run and other.config_kind == run.config_kind]
    source = escape(str(run.config_source))
    if not peers:
        return f"{run.config_kind.title()} config · no comparable peer", (
            f"<details><summary>Configuration</summary><small>{source} · No comparable peer.</small></details>"
        )

    keys = set(run.config).union(*(peer.config for peer in peers))
    rows = []
    labels = []
    for key in sorted(keys):
        value = config_value(run.config, key)
        variants = {}
        for peer in peers:
            other = config_value(peer.config, key)
            variants.setdefault(other, []).append(peer.root.name)
        if set(variants) == {value}:
            continue
        own = "unique" if value not in variants else "shared"
        labels.append(f"{key}={value[:65]} ({own})")
        rows.append(f'<tr><th scope="row">{escape(key)}</th><td><code>{escape(value)}</code></td>'
                    f'<td>{own}</td></tr>')
    fields = "field" if len(rows) == 1 else "fields"
    label = f"{run.config_kind.title()} config · {len(rows)} differing {fields}"
    tooltip = " · ".join([label, *labels[:5]])
    if len(labels) > 5:
        tooltip += f" · +{len(labels) - 5} more"
    comparison = ("<table><thead><tr><th>Field</th><th>This run</th><th>Value</th>"
                  "</tr></thead><tbody>"
                  + "".join(rows) + "</tbody></table>" if rows else "<p>No differing fields.</p>")
    return tooltip, (f"<details class='config'><summary>{label}</summary><small>{source}</small>"
                     f"{comparison}</details>")


def elapsed_cell(run):
    if run.elapsed is None:
        return "—"
    hours, remainder = divmod(round(run.elapsed), 3600)
    minutes, seconds = divmod(remainder, 60)
    return f'<span title="{escape(run.elapsed_source, quote=True)}">{hours:02}:{minutes:02}:{seconds:02}</span>'


def render(runs):
    sections = []
    summaries = []
    summary_headings = (
        "Run tag", "LibreLane", "PDK", "TT pass", "Util", "Elapsed", "Worst<br>setup",
        "Best<br>setup", "Setup<br>spread", "Setup<br>sum", "Setup<br>TNS sum",
        "Worst<br>hold", "Worst setup corner",
    )
    scores = {
        "utilization": [run.utilization for run in runs],
        "worst": [run.worst.values["setup_ws"] if run.worst else None for run in runs],
        "slack": [run.tt_sum("setup_ws") for run in runs],
        "tns": [run.tt_sum("setup_tns") for run in runs],
    }
    ranks = {}
    for mode, values in scores.items():
        order = sorted(range(len(runs)), key=lambda i: (
            values[i] is None, (values[i] if mode == "utilization" else -values[i])
            if values[i] is not None else 0, i
        ))
        ranks[mode] = {index: rank for rank, index in enumerate(order)}
    for index, run in enumerate(runs):
        style, status = run.status
        worst = run.worst
        typical = [row for row in run.rows if row.process == "tt"]
        bounded = False
        score = "Unranked (missing TT setup data)"
        if worst is not None:
            # If the minimum is zero and any corner was WNS-clamped, the
            # exact minimum might be positive unless a known zero pins it.
            bounded = worst.values["setup_ws"] == 0 and not any(
                r.values["setup_ws"] == 0 and "setup_ws" not in r.clamped for r in typical
            )
            score = ("Worst TT setup ≥0 ns (WNS fallback)" if bounded else
                     f'Worst TT setup {worst.values["setup_ws"]:+.3f} ns · {worst.name}')
        aggregates = []
        for mode, label in (("slack", "TT setup WS sum"), ("tns", "TT setup TNS sum")):
            value = scores[mode][index]
            if value is None:
                aggregates.append(f"{label} unavailable")
                continue
            aggregate_bounded = mode == "slack" and any(
                "setup_ws" in row.clamped for row in run.rows if row.process == "tt"
            )
            aggregates.append(f"{label} {'≥' if aggregate_bounded else ''}{value:+.3f} ns")
        notes = f'<small>{escape(" · ".join(aggregates))}</small>' + "".join(f'<small>{escape(note)}</small>' for note in run.notes)
        utilization = f"{run.utilization:.2%}" if run.utilization is not None else "—"
        label = escape(run.root.name)
        location = escape(str(run.root), quote=True)
        tooltip, config = config_details(run, runs)
        elapsed = elapsed_cell(run)
        meta = (run.config or {}).get("meta")
        version = meta.get("librelane_version") if isinstance(meta, dict) else None
        version = version.strip() if isinstance(version, str) and version.strip() else None
        version_display = escape(version) if version else "—"
        pdk_root = (run.config or {}).get("PDK_ROOT")
        revision_match = re.search(r"(?:^|[/\\])versions[/\\]([0-9a-f]{7,64})(?=[/\\]|$)", pdk_root, re.I) if isinstance(pdk_root, str) else None
        revision = revision_match[1] if revision_match else None
        revision_display = escape(revision) if revision else "—"
        revision_preview = (f'<code class="pdk-hash" title="{revision_display}">{revision_display}</code>'
                            if revision else revision_display)
        heading = (f'<tr class="run"><th colspan="9" scope="rowgroup" title="{location}">'
                   f'{label} <span>{escape(status)} · {escape(score)} · Final utilisation {utilization} · Elapsed</span> {elapsed} · LibreLane {version_display} · PDK {revision_display}{notes}{config}</th></tr>')
        body = []
        for row in run.rows:
            outcome = {True: "Pass", False: "Fail", None: "Unknown"}[row.passes]
            body.append(f'<tr><th scope="row">{escape(row.name)}</th><td>{row.process.upper()}</td>'
                        + "".join(cell(row, key) for key, *_ in METRICS)
                        + f"<td>{outcome}</td></tr>")
        if not body:
            body.append('<tr><td colspan="9">No recognised post-route timing corners.</td></tr>')
        attributes = " ".join(f'data-{mode}="{rank[index]}"' for mode, rank in ranks.items())
        sections.append(f'<tbody id="run-{index}" class="{style}" {attributes}>{heading}{"".join(body)}</tbody>')
        ws = [row.values["setup_ws"] for row in typical] if worst else []
        hold = [row.values["hold_ws"] for row in typical]
        best = max(ws) if ws else None
        any_clamped = any("setup_ws" in row.clamped for row in typical)
        spread = max(ws) - min(ws) if ws and not any_clamped else None
        worst_hold = min(hold) if all(run.variants.values()) and None not in hold else None
        bound_hold = worst_hold == 0 and all(
            row.values["hold_ws"] != 0 or "hold_ws" in row.clamped for row in typical
        )
        values = (
            summary_cell(scores["worst"][index], bounded),
            summary_cell(best, any_clamped),
            summary_cell(spread),
            summary_cell(scores["slack"][index], any_clamped),
            summary_cell(scores["tns"][index]),
            summary_cell(worst_hold, bound_hold),
        )
        corner = worst.name if worst and not bounded else None
        pass_fraction = sum(row.passes is True for row in typical) / len(typical) if style != "incomplete" else None
        sort_values = (
            run.root.name, version, revision, pass_fraction, run.utilization, run.elapsed,
            scores["worst"][index], best, spread, scores["slack"][index],
            scores["tns"][index], worst_hold, corner,
        )
        sort_data = escape(json.dumps(sort_values), quote=True)
        summaries.append(
            f'<tr class="{style}" {attributes} data-columns="{sort_data}"><th scope="row" title="{escape(tooltip, quote=True)}"><a href="#run-{index}">{label}</a></th>'
            f'<td>{version_display}</td><td>{revision_preview}</td><td>{escape(status)}</td><td>{utilization}</td><td>{elapsed}</td>{"".join(values)}<td>{escape(corner) if corner else "—"}</td></tr>'
        )
    sortable_headings = "".join(
        f'<th scope="col"><button type="button">{label}</button></th>' for label in summary_headings
    )
    headings = "".join(f"<th scope='col'>{escape(label)} (ns)</th>" for _, label, *_ in METRICS)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>LibreLane timing scorecard</title>
<style>
body{{font:15px system-ui,sans-serif;color:#172332;margin:2rem auto;padding:0 1rem}}
h1{{margin-bottom:.35rem}} p{{max-width:85ch}} .scroll{{overflow:auto}}
table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;white-space:nowrap}}
thead{{background:#23364c;color:white}} td,th{{padding:.55rem .65rem;text-align:right;border-bottom:1px solid #25394c25}}
th:first-child,th.run{{text-align:left}} tbody{{border-top:8px solid white}}
 .pass{{background:#e4f5e9}}  .mixed{{background:#fff3cd}}
 .fail{{background:#ffe4e4}}  .incomplete{{background:#edf0f3}}
.run th{{white-space:normal;text-align:left;background:#20354a12}} .run span{{font-weight:500;margin-left:.6rem}}
.config{{margin-top:.4rem}} .config summary{{cursor:pointer}} .config table{{white-space:normal;overflow-wrap:anywhere}}
.pdk-hash{{display:inline-block;width:6.7ch;overflow:hidden;text-overflow:ellipsis;
white-space:nowrap;vertical-align:bottom;user-select:all}}
.config th,.config td{{text-align:left;vertical-align:top}}
#run-summary thead button{{font:inherit;font-weight:700;color:inherit;background:none;border:0;
padding:0;cursor:pointer;text-align:inherit}}
#run-summary thead button:hover{{text-decoration:underline}}
#run-summary th[aria-sort="ascending"] button::after{{content:" ↑"}}
#run-summary th[aria-sort="descending"] button::after{{content:" ↓"}}
small{{display:block;font-weight:400}} .negative{{color:#9d1521;font-weight:700}} .missing{{color:#536173}}
</style></head><body><h1>LibreLane timing scorecard</h1>
<p>The default ranking uses the minimum TT setup worst slack across nom, min and max.
The alternate rankings add setup worst slack or setup TNS across TT rows. Higher is
better, so a TNS sum closer to zero ranks higher. A missing TT value puts a run last
for that ranking. Final utilisation sorts lowest first, with missing values last.
Ties retain the default run order.</p>
<p>
A TT row passes when setup and hold slack are nonnegative. Green means all TT rows
pass, yellow means some pass, red means none pass, and grey means TT status is incomplete.
FF and SS are shown for comparison.</p>
<p>WS = worst slack. R2R = register-to-register. † = WNS fallback at zero, so the positive
margin is unknown. Unranked runs lack a setup value for at least one required TT corner.
Values are displayed in ns.</p>
<p><label for="run-sort">Sort runs by </label>
<select id="run-sort">
<option value="" hidden>Custom column sort</option>
<option value="worst" selected>Worst TT setup slack (best first)</option>
<option value="slack">Sum of TT setup slack (best first)</option>
<option value="tns">Sum of TT setup TNS (best first)</option>
<option value="utilization">Final utilisation (lowest first)</option>
</select></p>
<h2>TT run summary</h2>
<p>Metrics are in ns. Spread is best minus worst setup slack across TT corners.
Final utilisation comes from <code>design__instance__utilization</code> in final/metrics.json.
Hover over an elapsed time for its source, or over a run tag
for config changes, or expand its configuration under Corner details. Resolved and
source configs are compared with peers of the same kind.
A ≥ value is a lower bound from WNS-only data. Select a run tag to jump to its corner details.</p>
<div class="scroll"><table id="run-summary"><thead><tr>
{sortable_headings}
</tr></thead><tbody>{''.join(summaries)}</tbody></table></div>
<h2>Corner details</h2>
<div class="scroll"><table id="scorecard"><thead><tr><th scope="col">Timing corner</th><th scope="col">Process</th>
{headings}<th scope="col">Timing</th></tr></thead>
{''.join(sections)}
</table></div>
<script>
const sort = document.getElementById("run-sort");
const table = document.getElementById("scorecard");
const summaryTable = document.getElementById("run-summary");
const summary = summaryTable.tBodies[0];
const headers = Array.from(summaryTable.tHead.rows[0].cells);
const columnValues = new Map(Array.from(summary.rows, row => [row, JSON.parse(row.dataset.columns)]));
const textOrder = new Intl.Collator(undefined, {{numeric: true, sensitivity: "base"}});
let activeHeader = null;
let direction = 1;

headers.forEach((header, index) => {{
    header.querySelector("button").addEventListener("click", () => {{
        direction = activeHeader === header ? -direction : 1;
        if (activeHeader) activeHeader.removeAttribute("aria-sort");
        activeHeader = header;
        header.setAttribute("aria-sort", direction === 1 ? "ascending" : "descending");
        sort.value = "";
        const rows = Array.from(summary.rows).sort((a, b) => {{
            const left = columnValues.get(a)[index];
            const right = columnValues.get(b)[index];
            if (left === null || right === null) return Number(left === null) - Number(right === null);
            const result = typeof left === "number" ? left - right : textOrder.compare(left, right);
            return direction * result;
        }});
        for (const row of rows) summary.appendChild(row);
    }});
}});
sort.addEventListener("change", () => {{
    if (!sort.value) return;
    if (activeHeader) activeHeader.removeAttribute("aria-sort");
    activeHeader = null;
    const compare = (a, b) => Number(a.dataset[sort.value]) - Number(b.dataset[sort.value]);
    for (const row of Array.from(summary.rows).sort(compare)) summary.appendChild(row);
    for (const group of Array.from(table.tBodies).sort(compare)) table.appendChild(group);
}});
</script></body></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", help=f"Run directories, *{SUMMARY_SUFFIX} files, or globs")
    parser.add_argument("-o", "--output", type=Path, default=Path("timing-scorecard.html"))
    args = parser.parse_args()
    paths = []
    for argument in args.runs:
        path = Path(argument)
        matches = sorted(glob(argument)) if not path.exists() else []
        paths.extend(Path(match).absolute() for match in matches)
        if not matches:
            paths.append(path.absolute())

    by_run = {}
    failures = False
    # Process live directories first so a glob matching both inputs prefers live data.
    for path in sorted(dict.fromkeys(paths), key=lambda path: not path.is_dir()):
        suffix = next((suffix for suffix in (SUMMARY_SUFFIX, LEGACY_SUMMARY_SUFFIX)
                       if path.name.endswith(suffix)), None)
        try:
            if path.is_dir():
                run = load_run(path)
                archive = summary_path(run.root)
                if archive.resolve() == args.output.resolve():
                    parser.error("HTML output must not overwrite a run summary")
                try:
                    if run.rows or not archive.exists():
                        save_summary(run)
                    else:
                        run = load_summary(archive)
                        run.notes.append("Live directory has no timing rows.")
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                    run.notes.append(f"Run summary unavailable: {error}")
                    print(f"{path}: {error}", file=sys.stderr)
                    failures = True
            elif suffix:
                if path.resolve() == args.output.resolve():
                    parser.error("HTML output must not overwrite a run summary")
                key = (path.parent / path.name[:-len(suffix)]).resolve()
                if key in by_run:
                    continue
                run = load_summary(path)
            else:
                raise ValueError("expected a run directory or timing summary")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            print(f"{path}: {error}", file=sys.stderr)
            failures = True
            continue
        by_run.setdefault(run.root.resolve(), run)
    runs = list(by_run.values())
    if not runs:
        parser.exit(1, "No usable run inputs.\n")
    runs.sort(key=lambda run: (run.worst is None,
                               -run.worst.values["setup_ws"] if run.worst else 0,
                               run.root.name.casefold(), str(run.root)))
    try:
        args.output.write_text(render(runs), encoding="utf-8")
    except OSError as error:
        parser.exit(1, f"{error}\n")
    print(f"Wrote {args.output} ({len(runs)} runs)", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
