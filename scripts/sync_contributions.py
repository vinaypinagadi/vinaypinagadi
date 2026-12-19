"""Fetch live GitHub contributions and regenerate contribution-city.svg & profile-signal.svg."""

from __future__ import annotations

import argparse
from datetime import datetime
import html
import json
from pathlib import Path
import re
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
CITY_OUT = ROOT / "assets" / "contribution-city.svg"
SIGNAL_OUT = ROOT / "assets" / "profile-signal.svg"
HEADERS = {"User-Agent": "vinaypinagadi-profile-sync/1.0"}


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_contributions(username: str) -> dict:
    raw = fetch_text(f"https://github.com/users/{username}/contributions")
    tds = re.findall(r"<td\b([^>]*)>.*?</td>", raw, re.S)
    tips = dict(re.findall(r'<tool-tip[^>]*for="([^"]+)"[^>]*>(.*?)</tool-tip>', raw, re.S))

    days: list[dict] = []
    for attrs in tds:
        dm = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', attrs)
        lm = re.search(r'data-level="(\d)"', attrs)
        im = re.search(r'id="([^"]+)"', attrs)
        if not (dm and lm):
            continue
        dt = dm.group(1)
        lvl = int(lm.group(1))
        tid = im.group(1) if im else ""
        tip = re.sub(r"\s+", " ", html.unescape(tips.get(tid, ""))).strip()
        cm = re.match(r"^(\d+)\s+contribution", tip)
        cnt = int(cm.group(1)) if cm else (lvl * 2 if lvl > 0 else 0)
        days.append({"date": dt, "level": lvl, "count": cnt, "tip": tip})

    if not days:
        raise RuntimeError(f"Failed to parse GitHub contribution calendar for {username}")

    days.sort(key=lambda d: d["date"])

    hm = re.search(
        r'<h2[^>]*id="js-contribution-activity-description"[^>]*>(.*?)</h2>'
        r'|<h2[^>]*>\s*([\d,]+)\s+contributions\s+in\s+the\s+last\s+year',
        raw,
        re.S | re.I,
    )
    header_total = None
    if hm:
        txt = re.sub(r"<[^>]+>", " ", hm.group(0))
        nm = re.search(r"([\d,]+)", txt)
        if nm:
            header_total = int(nm.group(1).replace(",", ""))

    sum_counts = sum(d["count"] for d in days)
    total_contribs = header_total if header_total is not None else sum_counts

    longest_streak = 0
    run = 0
    for d in days:
        if d["count"] > 0:
            run += 1
            longest_streak = max(longest_streak, run)
        else:
            run = 0

    current_streak = 0
    idx = len(days) - 1
    if idx >= 0 and days[idx]["count"] == 0:
        idx -= 1
    while idx >= 0 and days[idx]["count"] > 0:
        current_streak += 1
        idx -= 1

    return {
        "username": username,
        "days": days,
        "total": total_contribs,
        "active_days": sum(1 for d in days if d["count"] > 0),
        "longest_streak": longest_streak,
        "current_streak": current_streak,
        "peak_day": max(days, key=lambda d: d["count"]),
        "latest_active": next((d for d in reversed(days) if d["count"] > 0), days[-1]),
    }


def fetch_profile_counts(username: str) -> dict[str, int] | None:
    try:
        user = json.loads(fetch_text(f"https://api.github.com/users/{username}"))
        stars = 0
        page = 1
        while page <= 5:
            repos = json.loads(
                fetch_text(f"https://api.github.com/users/{username}/repos?per_page=100&page={page}")
            )
            if not repos:
                break
            stars += sum(int(r.get("stargazers_count", 0)) for r in repos)
            if len(repos) < 100:
                break
            page += 1
        return {
            "stars": stars,
            "public_repos": int(user.get("public_repos", 0)),
            "followers": int(user.get("followers", 0)),
        }
    except Exception:
        return None


def build_contribution_city(data: dict) -> str:
    username: str = data["username"]
    days: list[dict] = data["days"]
    total_contribs: int = data["total"]
    active_days: int = data["active_days"]
    longest_streak: int = data["longest_streak"]
    current_streak: int = data["current_streak"]
    peak_day: dict = data["peak_day"]
    latest_active: dict = data["latest_active"]

    weeks = (len(days) + 6) // 7
    grid: dict[tuple[int, int], tuple[int, int, str, str]] = {}
    for idx, d in enumerate(days):
        w = idx // 7
        day = idx % 7
        if d["count"] > 0:
            tip = d["tip"] or f"{d['date']}: {d['count']} contributions"
            grid[(w, day)] = (d["count"], d["level"], d["date"], tip)

    ox, oy = 330.0, 96.0
    dx_w, dy_w = 9.4, 4.7
    dx_d, dy_d = -9.4, 4.7

    def iso(w: float, d: float, z: float = 0.0) -> tuple[float, float]:
        return (ox + w * dx_w + d * dx_d, oy + w * dy_w + d * dy_d - z)

    def pts(p_list: list[tuple[float, float]]) -> str:
        return " ".join(f"{x:.1f},{y:.1f}" for x, y in p_list)

    peak_count = max(1, peak_day["count"])
    scale_k = min(3.2, 54.0 / peak_count)

    elems = []
    # 1. Isometric base matrix & extruded 3D contribution towers (start standing at t=0 + sweep wave)
    for s in range(weeks + 7):
        for w in range(weeks):
            d = s - w
            if not (0 <= d < 7):
                continue
            p0 = iso(w, d, 0)
            p1 = iso(w + 1, d, 0)
            p2 = iso(w + 1, d + 1, 0)
            p3 = iso(w, d + 1, 0)
            elems.append(
                f'<polygon points="{pts([p0, p1, p2, p3])}" fill="#0c353a" stroke="#072023" stroke-width="0.65"/>'
            )
            info = grid.get((w, d))
            if info:
                cnt, lvl, dt, tip = info
                zh = 4.5 + cnt * scale_k
                zh_hi = zh * 1.24 + 2.0

                t0 = iso(w, d, zh)
                t1 = iso(w + 1, d, zh)
                t2 = iso(w + 1, d + 1, zh)
                t3 = iso(w, d + 1, zh)

                h0 = iso(w, d, zh_hi)
                h1 = iso(w + 1, d, zh_hi)
                h2 = iso(w + 1, d + 1, zh_hi)
                h3 = iso(w, d + 1, zh_hi)

                level_pal = {
                    1: ("#2dd4bf", "#14b8a6", "#0f766e"),
                    2: ("#5eead4", "#2dd4bf", "#0d9488"),
                    3: ("#99f6e4", "#34d399", "#0f766e"),
                    4: ("#ccfbf1", "#5eead4", "#14b8a6"),
                }
                top_c, left_c, right_c = level_pal.get(lvl, level_pal[1])

                # Smooth standing wave scanning chronologically across all 53 weeks
                tw0 = round((w / max(1, weeks)) * 0.72, 3)
                tw1 = round(min(0.86, tw0 + 0.09), 3)
                tw2 = round(min(0.98, tw1 + 0.11), 3)
                kt = f"0;{tw0};{tw1};{tw2};1" if tw0 > 0 else f"0;{tw1};{tw2};1"

                full_left = pts([p3, p2, t2, t3])
                hi_left = pts([p3, p2, h2, h3])
                full_right = pts([p1, p2, t2, t1])
                hi_right = pts([p1, p2, h2, h1])
                full_top = pts([t0, t1, t2, t3])
                hi_top = pts([h0, h1, h2, h3])

                if tw0 > 0:
                    vals_l = f"{full_left};{full_left};{hi_left};{full_left};{full_left}"
                    vals_r = f"{full_right};{full_right};{hi_right};{full_right};{full_right}"
                    vals_t = f"{full_top};{full_top};{hi_top};{full_top};{full_top}"
                else:
                    vals_l = f"{full_left};{hi_left};{full_left};{full_left}"
                    vals_r = f"{full_right};{hi_right};{full_right};{full_right}"
                    vals_t = f"{full_top};{hi_top};{full_top};{full_top}"

                safe_tip = html.escape(tip)
                elems.append(
                    f"<g><title>{safe_tip}</title>"
                    f'<polygon points="{full_left}" fill="{left_c}">'
                    f'<animate attributeName="points" values="{vals_l}" keyTimes="{kt}" dur="9s" repeatCount="indefinite"/>'
                    f"</polygon>"
                    f'<polygon points="{full_right}" fill="{right_c}">'
                    f'<animate attributeName="points" values="{vals_r}" keyTimes="{kt}" dur="9s" repeatCount="indefinite"/>'
                    f"</polygon>"
                    f'<polygon points="{full_top}" fill="{top_c}">'
                    f'<animate attributeName="points" values="{vals_t}" keyTimes="{kt}" dur="9s" repeatCount="indefinite"/>'
                    f"</polygon>"
                    f"</g>"
                )
                if lvl >= 3:
                    bx, by = iso(w + 0.5, d + 0.5, zh + 4.5)
                    b_col = "#ccfbf1" if lvl == 4 else "#99f6e4"
                    elems.append(
                        f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="1.7" fill="{b_col}" opacity="0.55">'
                        f'<animate attributeName="opacity" values="0.35;0.95;0.35" dur="2.6s" begin="{w*0.04:.2f}s" repeatCount="indefinite"/>'
                        f"</circle>"
                    )

    # 2. Month labels along chronological southwest base edge
    month_labels = []
    last_month = ""
    last_lx = -999.0
    for w in range(weeks):
        idx = w * 7
        if idx >= len(days):
            break
        m_str = datetime.strptime(days[idx]["date"], "%Y-%m-%d").strftime("%b")
        if m_str != last_month:
            last_month = m_str
            lx, ly = iso(w + 0.5, 8.6, 0)
            if lx - last_lx >= 42.0:
                last_lx = lx
                month_labels.append(
                    f'<text x="{lx:.1f}" y="{ly:.1f}" font-family="\'SFMono-Regular\', Consolas, monospace" '
                    f'font-size="9" fill="#5eead4" opacity="0.62">{m_str}</text>'
                )

    streak_text = (
        f"{current_streak}d active streak" if current_streak > 0 else f"Best streak: {longest_streak}d"
    )
    legend_colors = ["#0c353a", "#2dd4bf", "#5eead4", "#99f6e4", "#ccfbf1"]
    legend = "".join(
        f'<rect x="{786 + i * 13}" y="395" width="9" height="9" rx="2" fill="{col}" stroke="#072023" stroke-width="0.6"/>'
        for i, col in enumerate(legend_colors)
    )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="432" viewBox="0 0 900 432">
<defs>
  <linearGradient id="ccBg" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0%" stop-color="#042225"/>
    <stop offset="65%" stop-color="#06292d"/>
    <stop offset="100%" stop-color="#041b1e"/>
  </linearGradient>
  <clipPath id="ccClip"><rect x="1" y="1" width="898" height="430" rx="14"/></clipPath>
  <style>
    .ccPulse {{ animation: ccp 2.2s ease-in-out infinite; }}
    @keyframes ccp {{ 0%,100% {{ opacity: 1; }} 50% {{ opacity: 0.35; }} }}
  </style>
</defs>
<g clip-path="url(#ccClip)">
  <rect x="1" y="1" width="898" height="430" rx="14" fill="url(#ccBg)"/>
  <circle class="ccPulse" cx="41" cy="50" r="3" fill="#2dd4bf"/>
  <text x="51" y="54" font-family="'SFMono-Regular', Consolas, monospace" font-size="11" font-weight="600" fill="#5eead4" letter-spacing="2.4">CONTRIBUTION CITY · LIVE GITHUB</text>
  <text x="36" y="104" font-family="'Segoe UI', Ubuntu, Arial, sans-serif" font-size="42" font-weight="800" fill="#f0f6fc">{total_contribs}</text>
  <text x="36" y="128" font-family="'Segoe UI', Ubuntu, Arial, sans-serif" font-size="13.5" fill="#5eead4">contributions in the last year</text>
  <text x="36" y="164" font-family="'Segoe UI', Ubuntu, Arial, sans-serif" font-size="12.5" fill="#99f6e4">{active_days} active days · {streak_text}</text>
  <text x="36" y="185" font-family="'Segoe UI', Ubuntu, Arial, sans-serif" font-size="12.5" fill="#99f6e4">Peak day: {peak_day['count']} ({peak_day['date']})</text>
  <text x="36" y="206" font-family="'Segoe UI', Ubuntu, Arial, sans-serif" font-size="12.5" fill="#99f6e4">Latest: {latest_active['count']} ({latest_active['date']})</text>

  <text x="36" y="384" font-family="'SFMono-Regular', Consolas, monospace" font-size="11" fill="#5eead4">@{html.escape(username)} · {days[0]['date']} → {days[-1]['date']}</text>
  <text x="36" y="404" font-family="'Segoe UI', Ubuntu, Arial, sans-serif" font-size="11" fill="#5eead4" opacity="0.65">Auto-synced 3D extrusion scaled to actual daily GitHub contributions</text>

  {"".join(elems)}
  {"".join(month_labels)}

  <text x="778" y="403" text-anchor="end" font-family="'SFMono-Regular', Consolas, monospace" font-size="9.5" fill="#5eead4" opacity="0.7">Less</text>
  {legend}
  <text x="857" y="403" font-family="'SFMono-Regular', Consolas, monospace" font-size="9.5" fill="#5eead4" opacity="0.7">More</text>
</g>
<rect x="1" y="1" width="898" height="430" rx="14" fill="none" stroke="#14b8a6" stroke-opacity="0.4" stroke-width="1"/>
</svg>'''


def sync_profile_signal(data: dict, profile: dict[str, int] | None) -> None:
    if not SIGNAL_OUT.exists():
        return
    svg = SIGNAL_OUT.read_text(encoding="utf-8")
    total = data["total"]
    days = data["days"]

    # Update Contributions number & tooltip
    svg = re.sub(r"<title>Contributions: \d+([^<]*)</title>", f"<title>Contributions: {total}\\1</title>", svg)
    svg = re.sub(
        r'(<text x="34" y="25"[^>]*>Contributions</text><path d=")[^"]*("[^>]*><text x="16" y="60"[^>]*>)\d+(</text>)',
        lambda m: f"{m.group(1)}{_weekly_sparkline(days)}{m.group(2)}{total}{m.group(3)}",
        svg,
    )

    if profile is not None:
        stars = profile["stars"]
        followers = profile["followers"]
        svg = re.sub(r"<title>Stars: \d+([^<]*)</title>", f"<title>Stars: {stars}\\1</title>", svg)
        svg = re.sub(
            r'(<text x="34" y="25"[^>]*>Stars</text><path [^>]*><text x="16" y="60"[^>]*>)\d+(</text>)',
            lambda m: f"{m.group(1)}{stars}{m.group(2)}",
            svg,
        )
        svg = re.sub(r"<title>Followers: \d+([^<]*)</title>", f"<title>Followers: {followers}\\1</title>", svg)
        svg = re.sub(
            r'(<text x="34" y="25"[^>]*>Followers</text><path [^>]*><text x="16" y="60"[^>]*>)\d+(</text>)',
            lambda m: f"{m.group(1)}{followers}{m.group(2)}",
            svg,
        )

    ET.fromstring(svg)
    SIGNAL_OUT.write_text(svg, encoding="utf-8")


def _weekly_sparkline(days: list[dict]) -> str:
    # Build smooth SVG path across the most recent 16 weeks (x=16..186, y=68 down-to-48)
    weeks = [sum(d["count"] for d in days[i : i + 7]) for i in range(max(0, len(days) - 112), len(days), 7)]
    peak = max(1, max(weeks, default=1))
    coords = []
    for i, val in enumerate(weeks):
        x = 16.0 + (i / max(1, len(weeks) - 1)) * 170.0
        y = 68.0 - (val / peak) * 18.0
        coords.append((x, y))
    if not coords:
        return "M 16,68 L 186,68"
    return "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in coords)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync Contribution City SVG with live GitHub contributions.")
    parser.add_argument("--user", default="vinaypinagadi", help="GitHub username")
    args = parser.parse_args()

    data = fetch_contributions(args.user)
    profile = fetch_profile_counts(args.user)

    city_svg = build_contribution_city(data)
    ET.fromstring(city_svg)
    CITY_OUT.write_text(city_svg, encoding="utf-8")

    sync_profile_signal(data, profile)

    print(
        f"Synced @{args.user}: {data['total']} contributions, "
        f"{data['active_days']} active days, latest={data['latest_active']['date']} ({data['latest_active']['count']})"
    )


if __name__ == "__main__":
    main()
