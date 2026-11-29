#!/usr/bin/env python3
"""Tech job-market charts for the ai-jobs topic, printed as a Markdown section.

  uv run scripts/jobs_data.py [--since 2020] [--out FILE]

Downloads open data and prints a "## Job-market data" section with Mermaid xychart
blocks, a legend under each chart and a table of the latest readings:

- Indeed Hiring Lab Job Postings Index (CC BY 4.0, refreshed weekly):
  UK postings by occupational sector (software, data, IT) and total postings in the UK,
  Spain and the Netherlands, indexed to 1 February 2020 = 100.
- Indeed Hiring Lab AI Tracker: share of postings mentioning AI (UK, Netherlands).
- Indeed Hiring Lab Remote Tracker: share of UK postings offering remote/hybrid work, by sector.
- Eurostat job vacancy rate (jvs_q_r21, NACE Rev. 2.1): section K (telecoms, computer
  programming, IT consulting and information services) versus the whole economy, for
  Spain, the Netherlands and the EU. The UK is not in Eurostat.

Indeed does not publish sector-level data for Spain or the Netherlands, so the
country-by-sector split is available for the UK only.
"""
import argparse
import csv
import datetime as dt
import io
import sys
from collections import defaultdict

import requests

HL = "https://raw.githubusercontent.com/hiring-lab"
POSTINGS = HL + "/job_postings_tracker/master"
AI_CSV = HL + "/ai-tracker/master/AI_posting.csv"
REMOTE_CSV = HL + "/remote-tracker/master/remote_postings.csv"
REMOTE_SECTOR_CSV = HL + "/remote-tracker/master/remote_postings_sector.csv"
EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/jvs_q_r21"

# Human-readable pages to cite in the update (the CSVs above are the data behind them).
SRC_INDEED = "https://github.com/hiring-lab/job_postings_tracker"
SRC_AI = "https://github.com/hiring-lab/ai-tracker"
SRC_REMOTE = "https://github.com/hiring-lab/remote-tracker"
SRC_EUROSTAT = "https://ec.europa.eu/eurostat/databrowser/view/jvs_q_r21/default/table"

TECH_SECTORS = ["Software Development", "Data & Analytics", "IT Systems & Solutions",
                "IT Infrastructure, Operations & Support"]
COUNTRIES = {"GB": "UK", "ES": "Spain", "NL": "Netherlands"}


def get_csv(url):
    r = requests.get(url, timeout=120, headers={"User-Agent": "bulletin-data/1.0"})
    r.raise_for_status()
    return csv.DictReader(io.StringIO(r.text))


def quarter(date):
    return (date.year, (date.month - 1) // 3 + 1)


def qlabel(q):
    return f"Q{q[1]} {q[0] % 100:02d}"


def axis_label(q, i):
    """Year on first quarters only; other quarters get unique invisible labels
    (Mermaid needs distinct categories, and 28 visible labels collide)."""
    return str(q[0]) if q[1] == 1 or i == 0 else "\u200b" * (i + 1)


def quarterly_mean(points):
    """{date: value} -> {(year, q): mean}."""
    buckets = defaultdict(list)
    for d, v in points.items():
        buckets[quarter(d)].append(v)
    return {q: sum(vs) / len(vs) for q, vs in buckets.items()}


def series_from(rows, key_fn, value_col, keep):
    """Parse daily rows into {key: {date: float}} for rows where keep(row)."""
    out = defaultdict(dict)
    for row in rows:
        if not keep(row) or not row[value_col]:
            continue
        out[key_fn(row)][dt.date.fromisoformat(row["date"])] = float(row[value_col])
    return out


# ------------------------------------------------------------------ data

def load_indeed():
    total = {}
    for cc in COUNTRIES:
        s = series_from(get_csv(f"{POSTINGS}/{cc}/aggregate_job_postings_{cc}.csv"),
                        lambda r: r["jobcountry"], "indeed_job_postings_index_SA",
                        lambda r: r["variable"] == "total postings")
        total[cc] = s[cc]
    sectors = series_from(get_csv(f"{POSTINGS}/GB/job_postings_by_sector_GB.csv"),
                          lambda r: r["display_name"], "indeed_job_postings_index",
                          lambda r: r["variable"] == "total postings" and r["display_name"] in TECH_SECTORS)
    return total, sectors


def load_ai():
    return series_from(get_csv(AI_CSV), lambda r: r["jobcountry"], "AI_share_postings",
                       lambda r: r["jobcountry"] in ("GB", "NL", "ES"))


def load_remote():
    allp = series_from(get_csv(REMOTE_CSV), lambda r: "All postings", "remote_share_postings",
                       lambda r: r["jobcountry"] == "GB")
    names = {"techsoftware": "Software Development", "techinfo": "IT Operations & Helpdesk"}
    sec = series_from(get_csv(REMOTE_SECTOR_CSV), lambda r: names[r["normtitlecategory_consistent"]],
                      "remote_share_postings",
                      lambda r: r["jobcountry"] == "GB" and r["normtitlecategory_consistent"] in names)
    return {**allp, **sec}


def load_eurostat(since_year):
    params = [("geo", g) for g in ("ES", "NL", "EU27_2020")] + [
        ("nace_r2_1", "K"), ("nace_r2_1", "B-T"), ("indic_em", "JVR"), ("sizeclas", "TOTAL"),
        ("sinceTimePeriod", f"{since_year}-Q1"), ("format", "JSON"), ("lang", "EN")]
    r = requests.get(EUROSTAT, params=params, timeout=120)
    r.raise_for_status()
    d = r.json()
    ids, sizes, values = d["id"], d["size"], d["value"]
    cats = [d["dimension"][k]["category"]["index"] for k in ids]
    inv = [{v: k for k, v in c.items()} for c in cats]
    out = defaultdict(dict)  # (s_adj, nace, geo) -> {(y, q): value}
    for flat, v in values.items():
        flat, coord = int(flat), {}
        for k, size, lookup in zip(reversed(ids), reversed(sizes), reversed(inv)):
            coord[k] = lookup[flat % size]
            flat //= size
        y, q = coord["time"].split("-Q")
        out[(coord["s_adj"], coord["nace_r2_1"], coord["geo"])][(int(y), int(q))] = float(v)
    # Use seasonally adjusted data only if every series has it, so the lines are comparable.
    keys = [(nace, geo) for nace in ("K", "B-T") for geo in ("ES", "NL", "EU27_2020")]
    full = all(len(out.get(("SA", *k), {})) >= 0.9 * len(out.get(("NSA", *k), {})) > 0 for k in keys)
    adj = "SA" if full else "NSA"
    return {k: out.get((adj, *k), {}) for k in keys}, adj


# ----------------------------------------------------------------- output

def legend(names):
    return " ".join(f'<span class="chart-key k{i + 1}">{n}</span>' for i, n in enumerate(names))


def xychart(title, y_label, quarters, series, kind="line"):
    """series: list of (name, {quarter: value}). Returns a Markdown block."""
    labels = ", ".join(f'"{axis_label(q, i)}"' for i, q in enumerate(quarters))
    vals = [v for _, s in series for q, v in s.items() if q in quarters]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = max(0, lo - pad) if lo >= 0 else lo - pad, hi + pad
    lines = ["```mermaid", "xychart-beta", f'    title "{title}"', f"    x-axis [{labels}]",
             f'    y-axis "{y_label}" {lo:.0f} --> {hi:.0f}' if hi - lo > 10
             else f'    y-axis "{y_label}" {lo:.1f} --> {hi:.1f}']
    for _, s in series:
        pts = ", ".join(f"{s[q]:.1f}" for q in quarters)
        lines.append(f"    {kind} [{pts}]")
    lines.append("```")
    return "\n".join(lines) + "\n\n" + legend([n for n, _ in series]) + "\n"


def nearest(points, target):
    """Value at the latest date on or before target."""
    ds = [d for d in points if d <= target]
    return points[max(ds)] if ds else None


def fmt(v, digits=1):
    return "n/a" if v is None else f"{v:.{digits}f}"


def build(since):
    total, sectors = load_indeed()
    ai = load_ai()
    remote = load_remote()
    euro, euro_adj = load_eurostat(since)
    latest = max(max(s) for s in total.values())
    start = (since, 1)

    def qs(*dicts):
        """Quarters from the start year that every series has (Mermaid cannot plot gaps)."""
        common = set.intersection(*[set(d) for d in dicts if d])
        return sorted(q for q in common if q >= start)

    out = [
        "## Job-market data",
        "",
        f"Charts are quarterly averages (the latest quarter is to date); data to {latest:%-d %B %Y}. "
        "Indeed figures index job postings on Indeed to 1 February 2020 = 100. "
        "Indeed does not publish sector breakdowns for Spain or the Netherlands, so the sector "
        "split is for the UK.",
        "",
    ]

    # 1. UK tech sectors versus all UK postings.
    uk = [("All UK postings", quarterly_mean(total["GB"]))] + [
        (name, quarterly_mean(sectors[name])) for name in TECH_SECTORS if name in sectors]
    quarters = qs(*[s for _, s in uk])
    out += ["### UK tech job postings by occupation", "",
            xychart("UK postings on Indeed, 1 Feb 2020 = 100", "Index", quarters, uk),
            f"Source: Indeed Hiring Lab Job Postings Index, seasonally adjusted. [Indeed Hiring Lab]({SRC_INDEED})", ""]

    # 2. All postings by country.
    ctry = [(COUNTRIES[cc], quarterly_mean(total[cc])) for cc in COUNTRIES]
    quarters = qs(*[s for _, s in ctry])
    out += ["### All job postings: UK, Spain, Netherlands", "",
            xychart("All postings on Indeed, 1 Feb 2020 = 100", "Index", quarters, ctry),
            f"Source: Indeed Hiring Lab Job Postings Index, seasonally adjusted. [Indeed Hiring Lab]({SRC_INDEED})", ""]

    # 3. Eurostat: ICT vacancy rate versus whole economy.
    eu_series = []
    for nace, nace_name in (("K", "ICT"), ("B-T", "all sectors")):
        for geo, geo_name in (("ES", "Spain"), ("NL", "Netherlands")):
            if euro[(nace, geo)]:
                eu_series.append((f"{geo_name} {nace_name}", euro[(nace, geo)]))
    eu_k = euro[("K", "EU27_2020")]
    if eu_k:
        eu_series.append(("EU ICT", eu_k))
    if eu_series:
        quarters = qs(*[s for _, s in eu_series])
        adj_txt = "seasonally adjusted" if euro_adj == "SA" else "not seasonally adjusted, so expect some seasonal swing"
        out += ["### Job vacancy rate: ICT sector versus whole economy (Spain, Netherlands)", "",
                xychart("Job vacancy rate, % of posts", "%", quarters, eu_series),
                "ICT is NACE Rev. 2.1 section K (telecommunications, computer programming, IT consulting, "
                "computing infrastructure and information services). Whole economy is sections B to T "
                f"({adj_txt}). Spain's vacancy rate is structurally low, so compare each line with its own "
                f"history. Source: [Eurostat jvs_q_r21]({SRC_EUROSTAT})", ""]

    # 4. AI share of postings.
    ai_series = [(COUNTRIES[cc], quarterly_mean(ai[cc])) for cc in ("GB", "NL", "ES") if ai.get(cc)]
    quarters = qs(*[s for _, s in ai_series])
    out += ["### Share of job postings mentioning AI", "",
            xychart("Postings mentioning AI terms, % of all postings", "%", quarters, ai_series),
            "AI terms include machine learning, data science, artificial intelligence and generative AI. "
            f"Spain is not covered by the tracker. Source: [Indeed Hiring Lab AI Tracker]({SRC_AI})", ""]

    # 5. Remote and hybrid share of UK postings.
    rem = [(n, quarterly_mean(remote[n])) for n in ("All postings", "Software Development",
                                                     "IT Operations & Helpdesk") if remote.get(n)]
    quarters = qs(*[s for _, s in rem])
    out += ["### UK postings offering remote or hybrid work", "",
            xychart("UK postings advertising remote/hybrid work, %", "%", quarters, rem),
            f"Source: [Indeed Hiring Lab Remote Tracker]({SRC_REMOTE})", ""]

    # Table of latest readings.
    rows = []

    def add(name, points, unit, src):
        last = max(points)
        rows.append((name, fmt(points[last]), fmt(nearest(points, last - dt.timedelta(days=91))),
                     fmt(nearest(points, last - dt.timedelta(days=365))), unit, f"{last:%-d %b %Y}", src))

    add("UK all postings", total["GB"], "index", "Indeed")
    for name in TECH_SECTORS:
        if name in sectors:
            add(f"UK {name}", sectors[name], "index", "Indeed")
    add("Spain all postings", total["ES"], "index", "Indeed")
    add("Netherlands all postings", total["NL"], "index", "Indeed")
    for cc in ("GB", "NL"):
        if ai.get(cc):
            add(f"{COUNTRIES[cc]} AI share", ai[cc], "% of postings", "Indeed")
    if remote.get("Software Development"):
        add("UK software remote/hybrid share", remote["Software Development"], "% of postings", "Indeed")
    out += ["### Latest readings", "",
            "| Series | Latest | 3 months earlier | 1 year earlier | Unit | As of | Source |",
            "| --- | --- | --- | --- | --- | --- | --- |"]
    out += [f"| {' | '.join(r)} |" for r in rows]
    for nace, nace_name in (("K", "ICT"), ("B-T", "all sectors")):
        for geo, geo_name in (("ES", "Spain"), ("NL", "Netherlands"), ("EU27_2020", "EU")):
            s = euro[(nace, geo)]
            if s:
                last = max(s)
                prev = (last[0] - 1, last[1])
                q_before = (last[0], last[1] - 1) if last[1] > 1 else (last[0] - 1, 4)
                out.append(f"| {geo_name} {nace_name} vacancy rate | {fmt(s[last])} | {fmt(s.get(q_before))} | "
                           f"{fmt(s.get(prev))} | % of posts | {qlabel(last)} | Eurostat |")
    out.append("")
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--since", type=int, default=2020, help="first year to chart (default 2020)")
    p.add_argument("--out", help="write to this file instead of stdout")
    args = p.parse_args()
    try:
        text = build(args.since)
    except requests.RequestException as e:
        sys.exit(f"Download failed: {e}")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)


if __name__ == "__main__":
    main()
