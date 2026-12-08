"""'Agents at work': a live replay of the messages the agents exchanged, day by day.

Everything shown is taken from the simulation's real message log. Each day's
messages are grouped into problems: the agent that noticed the problem, the
messages that handled it, and whether it was solved. Identical messages within
a problem are shown once with a count.
"""

from __future__ import annotations

import json
import re
import threading
from collections import defaultdict
from pathlib import Path

import numpy as np

from outbreakcare import config as cfg
from outbreakcare.ontology import HealthState as H

TEMPLATE = Path(__file__).parent / "components" / "agent_flow.html"

# Colour by role (validated categorical slots + neutrals), glyph by agent type.
ROLES = {
    "citizen": {"color": "#f47230", "label": "Citizens"},
    "request": {"color": "#257de0", "label": "Request agents (ask for services)"},
    "resource": {"color": "#00b894", "label": "Resource agents (provide services)"},
    "coordinator": {"color": "#191919", "label": "Coordinator (BDI)"},
    "support": {"color": "#7a7a7a", "label": "Support agent"},
}
TYPE_INFO = {  # type: (role, glyph, subtitle)
    "moh": ("request", "person", "MOH Office"),
    "phi": ("request", "person", "PHI team"),
    "ambulance": ("request", "van", "Ambulance"),
    "lab": ("resource", "flask", "Testing lab"),
    "hospital": ("resource", "cross", "Hospital"),
    "icc": ("resource", "house", "Care centre"),
    "qc": ("resource", "house", "Quarantine centre"),
    "vaccination": ("resource", "syringe", "Vaccination"),
    "surveillance": ("support", "chart", "Surveillance"),
    "coordinator": ("coordinator", "person", "Regional Coordinator"),
}
# The canvas is the map: a control room strip for agents that cover the whole division,
# then the 9 areas as a 3x3 grid (pos (0, 0) bottom left).
WIDTH = 1000
ROOM_H = 108                     # control room strip
CELL_W, CELL_H = WIDTH / 3, 205
HEIGHT = int(ROOM_H + 3 * CELL_H)
CONTROL_ROOM = {"vaccination": 230, "coordinator": 450, "surveillance": 670, "moh": 890}
DOTS_TOP, DOTS_BOTTOM = 30, 64   # dot area inside a cell: below the area name, above the agents
SHORT = {"hospital": "Hospital", "lab": "Lab", "icc": "Care centre", "qc": "Quarantine"}


def cell_box(zone: int) -> tuple[float, float, float, float]:
    """x, y, width, height of an area's cell on the canvas."""
    x, y = cfg.ZONES[zone]["pos"]
    return x * CELL_W, ROOM_H + (2 - y) * CELL_H, CELL_W, CELL_H


def area_id(zone: int) -> str:
    return f"Area-{zone}"


_CTX = threading.local()          # citizen -> home area, for the run being drawn


def node_of(name: str) -> str:
    """Canvas node of a message sender/receiver: a citizen is drawn as its home area."""
    if name.startswith("Citizen"):
        home = getattr(_CTX, "home", None)
        return area_id(int(home[int(name.split("-")[1])])) if home is not None else "Area-0"
    return name


def build_nodes(agents: list[dict]) -> list[dict]:
    nodes = []
    for z in range(len(cfg.ZONES)):                      # anchors for messages to/from citizens
        x0, y0, w, h = cell_box(z)
        nodes.append({"id": area_id(z), "label": cfg.ZONES[z]["name"], "sub": "Citizens of this area",
                      "x": round(x0 + w / 2), "y": round(y0 + (DOTS_TOP + h - DOTS_BOTTOM) / 2),
                      "kind": "area", "zone": z, "role": "citizen", "color": ROLES["citizen"]["color"],
                      "glyph": "crowd", "joined": 0, "box": [round(x0), round(y0), round(w), round(h)]})
    by_zone: dict[int, list[dict]] = defaultdict(list)
    for a in agents:
        t = a["type"]
        if t not in TYPE_INFO:
            continue
        if t in CONTROL_ROOM:
            nodes.append(_node(a, CONTROL_ROOM[t], ROOM_H / 2 - 8, 24, a["name"]))
        else:
            by_zone[a.get("zone") or 0].append(a)
    for z, items in by_zone.items():                     # local agents in a row at the bottom of their area
        x0, y0, w, h = cell_box(z)
        gap = min(76, (w - 30) / max(1, len(items)))
        for i, a in enumerate(items):
            x = x0 + w / 2 + (i - (len(items) - 1) / 2) * gap
            short = SHORT.get(a["type"]) or a["name"].replace("-", " ")
            nodes.append(_node(a, x, y0 + h - 42, 16, short))
    return nodes


def _node(a: dict, x: float, y: float, r: int, label: str) -> dict:
    role, glyph, sub = TYPE_INFO[a["type"]]
    return {"id": a["name"], "label": label, "sub": sub, "full": a["name"], "x": round(x), "y": round(y), "r": r,
            "kind": "agent", "role": role, "color": ROLES[role]["color"], "glyph": glyph,
            "joined": a.get("joined", 0)}


def map_payload(res) -> dict:
    """Areas, citizen dots and their colour on every day (one character per citizen)."""
    zones = []
    for z, zone in enumerate(cfg.ZONES):
        x0, y0, w, h = cell_box(z)
        zones.append({"name": zone["name"], "code": zone["code"], "box": [round(x0), round(y0), round(w), round(h)]})
    xs, ys = [], []
    for (mx, my) in res.map_xy:                          # map_xy: cell corner + jitter in [0.06, 0.94]
        cx, cy = int(mx), int(my)
        fx, fy = (mx - cx - 0.06) / 0.88, (my - cy - 0.06) / 0.88
        x0, y0, w, h = cell_box(next(i for i, zz in enumerate(cfg.ZONES) if zz["pos"] == (cx, cy)))
        xs.append(round(x0 + 10 + fx * (w - 20), 1))
        ys.append(round(y0 + DOTS_TOP + (1 - fy) * (h - DOTS_TOP - DOTS_BOTTOM), 1))
    # dot colour: s = susceptible, i = infected, r = recovered, d = dead
    lut = np.full(int(max(H)) + 1, ord("s"), dtype=np.uint8)
    for st in (H.EXPOSED, H.PRESYMPTOMATIC, H.ASYMPTOMATIC, H.MILD, H.SEVERE, H.CRITICAL):
        lut[int(st)] = ord("i")
    lut[int(H.RECOVERED)], lut[int(H.DEAD)] = ord("r"), ord("d")
    states = [lut[row].tobytes().decode("ascii") for row in res.states]
    active = (res.zones.iloc[:, 1:].to_numpy() * res.scale).astype(int).tolist()
    return {"zones": zones, "dots": {"x": xs, "y": ys}, "states": states, "zoneActive": active,
            "roomH": ROOM_H}


# ---------------------------------------------------------------- labels
def label_for(perf: str, sender: str, receiver: str, d: dict) -> str:
    """A short, human-readable summary of what a message says."""
    action, typ = d.get("action"), d.get("type")
    if typ == "test-result":
        return "positive" if d.get("positive") else "negative"
    if typ == "positive-case":
        return "positive case"
    if typ == "quarantine-order":
        return "quarantine at home"
    if typ == "policy":
        return d.get("label", "policy")
    if typ == "situation":
        return f"{d.get('rate_per_100k', 0):.0f}/100k, growth x{d.get('weekly_growth', 1):.2f}"
    if typ in ("death", "discharge"):
        return typ
    if typ == "vaccination-done":
        return f"{d.get('doses', 0)} vaccinated"
    if action == "test":
        return "test me" if sender.startswith("Citizen") else f"test {len(d.get('citizens', []))} contacts"
    if action == "trace-contacts":
        return f"trace {len(d.get('cases', []))} case(s)"
    if action == "admit":
        n = len(d.get("citizens", [])) if "citizens" in d else 1
        return f"admit {n}" if "citizens" in d else f"admit ({d.get('need', '')})"
    if action == "transport":
        return f"need {d.get('need', '')} bed"
    if action == "enforce-policy":
        return "enforce policy"
    if action == "allocate-doses":
        return "doses please"
    if perf == "CFP":
        return f"{d.get('need', '')} bed?"
    if perf == "PROPOSE":
        if "allocation" in d:
            return f"offer, round {d.get('round', 1)}"
        return f"bid {d.get('score', 0):.2f}"
    if perf == "REFUSE":
        return "no bed" if "reason" in d and "bed" in str(d["reason"]) else "full"
    if perf == "AGREE":
        if isinstance(d.get("admitted"), list):
            return f"admitted {len(d['admitted'])}"
        return "admitted" if "admitted" in d else "will do"
    if perf == "ACCEPT_PROPOSAL":
        return "accepted"
    if perf == "REJECT_PROPOSAL":
        return "want more for hotspots" if "desired_share" in d else "rejected"
    if perf == "INFORM" and "admitted" in d:
        return "admitted"
    if perf == "FAILURE":
        return "no bed found"
    return ""


def _msg(r: dict) -> dict:
    return {"from": node_of(r["sender"]), "to": node_of(r["receiver"]), "perf": r["performative"],
            "label": label_for(r["performative"], r["sender"], r["receiver"], r["data"]), "count": 1}


# ---------------------------------------------------------------- live replay
# Every day is replayed problem by problem: an agent notices a problem (red),
# the agents exchange the messages that handle it, and the problem ends solved
# (green), partly solved (amber) or unsolved (red). Neutral episodes (reports,
# hospital updates) are shown in grey.
ORDER = ["testing", "cases", "tracing", "beds", "icu", "policy", "vaccines", "hospital-news", "other"]


def _kind(r: dict) -> str:
    """Which problem the first message of a conversation belongs to."""
    d, perf, s = r["data"], r["performative"], r["sender"]
    action, typ = d.get("action"), d.get("type")
    if action == "test":
        return "testing" if s.startswith("Citizen") else "tracing"
    if typ == "test-result":
        return "testing"
    if typ == "positive-case" or action == "trace-contacts":
        return "cases"
    if action == "admit" and s.startswith("MOH"):
        return "cases"
    if (action == "admit" and s.startswith("PHI")) or typ == "quarantine-order":
        return "tracing"
    if action == "transport" or s.startswith("Ambulance") or (perf == "FAILURE" and "bed" in str(d.get("reason", ""))):
        return "beds"
    if perf == "CFP" and s.startswith("Hospital"):
        return "icu"
    if typ in ("situation", "policy") or action == "enforce-policy":
        return "policy"
    if action == "allocate-doses" or "allocation" in d or typ == "vaccination-done":
        return "vaccines"
    if typ in ("death", "discharge"):
        return "hospital-news"
    return "other"


def _group(records: list[dict]) -> list[list]:
    """Identical messages (same sender, receiver, performative and label shape) become one with a count."""
    groups: dict[tuple, list] = {}
    for r in records:
        f, t = node_of(r["sender"]), node_of(r["receiver"])
        lab = label_for(r["performative"], r["sender"], r["receiver"], r["data"])
        key = (f, t, r["performative"], re.sub(r"\d+(\.\d+)?", "#", lab))
        if key in groups:
            groups[key][4] += 1
        else:
            groups[key] = [f, t, r["performative"], lab, 1]
    return list(groups.values())


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def _episode(kind, title, alerts, status, result, short, records) -> dict:
    return {"kind": kind, "title": title, "alerts": [{"agent": node_of(a), "says": s} for a, s in alerts],
            "status": status, "result": result, "short": short, "msgs": _group(records)}


def _by_area(requests: list[dict], scale: int, what: str) -> list[tuple[str, str]]:
    """One alert per area the requests came from, biggest first: the problem shows where it is."""
    counts: dict[str, int] = defaultdict(int)
    for r in requests:
        counts[node_of(r["sender"])] += 1
    return [(area, f"{k * scale:,} {what}") for area, k in sorted(counts.items(), key=lambda kv: -kv[1])]


def _ep_testing(rs, scale, ctx):
    reqs = [r for r in rs if r["data"].get("action") == "test"]
    results = [r for r in rs if r["data"].get("type") == "test-result"]
    pos = sum(bool(r["data"].get("positive")) for r in results)
    n = len(reqs) * scale
    parts = []
    if reqs:
        parts.append(f"{n:,} people with symptoms asked a lab for a test")
    if results:
        parts.append(f"{len(results) * scale:,} results came back, {pos * scale:,} positive")
    alerts = _by_area(reqs, scale, "feel sick")
    return _episode("testing", "People with symptoms get tested", alerts, "solved" if reqs else "info",
                    "; ".join(parts) + ".", f"✓ {n:,} tested" if reqs else "", rs)


def _ep_cases(rs, scale, ctx):
    cases = [r for r in rs if r["data"].get("type") == "positive-case"]
    traces = [r for r in rs if r["data"].get("action") == "trace-contacts"]
    icc_replies = [r for r in rs if r["sender"].startswith("ICC")]
    p = len(cases) * scale
    admitted = sum(len(r["data"].get("admitted", [])) for r in icc_replies) * scale
    rejected = sum(len(r["data"].get("rejected", [])) for r in icc_replies) * scale
    full = sorted({r["sender"] for r in icc_replies if r["performative"] == "REFUSE"})
    moh = next((r["receiver"] for r in cases), next((r["sender"] for r in rs if r["sender"].startswith("MOH")), "MOH"))
    alerts = [(moh, f"{p:,} new confirmed case{'s' if p != 1 else ''}")] if cases else []
    alerts += [(c, "Full: no free beds") for c in full]
    if traces:
        phis = sorted({r["receiver"] for r in traces})
        result = f"The MOH gave contact tracing to {', '.join(phis)}"
        if icc_replies:
            result += f"; {admitted:,} higher-risk patients moved to a care centre"
            if rejected:
                result += f", {rejected:,} isolate at home because the centre is full"
        return _episode("cases", "New confirmed cases", alerts, "solved", result + ".",
                        f"✓ Tracing started ({len(phis)} team{'s' if len(phis) > 1 else ''})", rs)
    if cases and not ctx["coordinated"]:
        return _episode("cases", "New confirmed cases", alerts, "unsolved",
                        "Nobody traces their contacts, because coordination is switched off.", "✗ No tracing", rs)
    return _episode("cases", "New confirmed cases", alerts, "info" if not cases else "solved",
                    f"{p:,} cases recorded by the MOH.", "", rs)


def _ep_tracing(rs, scale, ctx):
    tests = [r for r in rs if r["data"].get("action") == "test" and r["sender"].startswith("PHI")]
    qc_replies = [r for r in rs if r["sender"].startswith("QC")]
    n = sum(len(r["data"].get("citizens", [])) for r in tests) * scale
    in_centre = sum(len(r["data"].get("admitted", [])) for r in qc_replies) * scale
    full = sorted({r["sender"] for r in qc_replies if r["performative"] == "REFUSE"})
    per_phi: dict[str, int] = defaultdict(int)
    for r in tests:
        per_phi[r["sender"]] += len(r["data"].get("citizens", [])) * scale
    alerts = [(phi, f"Found {k:,} contacts") for phi, k in per_phi.items()]
    asked_centre = any(r["data"].get("action") == "admit" for r in rs)
    if not asked_centre and ctx["qcs"]:
        full = ctx["qcs"]                      # every centre was already full, so nobody asked
    alerts += [(c, "Full: no free beds") for c in full]
    at_home = n - in_centre
    if in_centre and at_home:
        where = f"{in_centre:,} in a quarantine centre, {at_home:,} quarantine at home"
    elif in_centre:
        where = "all in a quarantine centre"
    elif ctx["qcs"]:
        where = "the quarantine centres are full, so all quarantine at home"
    else:
        where = "there is no quarantine centre, so all quarantine at home"
    return _episode("tracing", "Contacts of cases are traced", alerts, "solved",
                    f"PHI teams found {_plural(n, 'contact')}: {where}. All are sent to a lab for a test.",
                    f"✓ {n:,} contacts quarantined", rs)


def _ep_beds(rs, scale, ctx):
    need = [r for r in rs if r["data"].get("action") == "transport"]
    admitted = [r for r in rs if r["performative"] in ("INFORM", "AGREE") and "admitted" in r["data"]
                and r["receiver"].startswith("Ambulance")]
    no_bed = [r for r in rs if r["performative"] == "FAILURE" and r["receiver"].startswith("Citizen")]
    no_trip = [r for r in rs if r["performative"] == "REFUSE" and r["sender"].startswith("Ambulance")]
    full = sorted({r["sender"] for r in rs if r["performative"] == "REFUSE" and r["sender"].startswith("Hospital")})
    n, a, f, t = (len(x) * scale for x in (need, admitted, no_bed, no_trip))
    alerts = _by_area(need, scale, "need a bed")
    alerts += [(h, "Full: no free beds") for h in full]
    how = "Ambulances asked every hospital for a bed and took each patient to the best offer" \
        if ctx["coordinated"] else "Ambulances drove each patient to the nearest hospital"
    result = f"{how}: {a:,} admitted"
    if f:
        result += f", {f:,} found no free bed"
    if t:
        result += f", {t:,} waited because every ambulance was busy"
    status = "solved" if not (f or t) else "partly" if a else "unsolved"
    short = f"✓ {a:,} admitted" if status == "solved" else f"{a:,} admitted, {f + t:,} without a bed"
    return _episode("beds", "Severe patients need a hospital bed", alerts, status, result + ".", short, rs)


def _ep_icu(rs, scale, ctx):
    managers = sorted({r["sender"] for r in rs if r["performative"] == "CFP"})
    convs = {r["conversation"] for r in rs if r["performative"] == "CFP"}
    moved = len({r["conversation"] for r in rs if r["performative"] == "INFORM" and "admitted" in r["data"]})
    n = len(convs)
    status = "solved" if moved == n else "partly" if moved else "unsolved"
    return _episode("icu", "Critical patients need an ICU bed",
                    [(m, "My ICU is full: critical patient") for m in managers], status,
                    f"Hospitals with a full ICU asked the others for a bed (Contract Net): {moved * scale:,} of "
                    f"{n * scale:,} critical patients moved to another hospital's ICU.",
                    f"✓ {moved * scale:,} moved to ICU" if moved else "✗ No ICU bed free", rs)


def _ep_policy(rs, scale, ctx):
    sit = next((r for r in rs if r["data"].get("type") == "situation"), None)
    pol = next((r for r in rs if r["data"].get("type") == "policy"), None)
    alerts = []
    if sit:
        s = sit["data"]
        hot = [cfg.ZONES[int(z)]["name"] for z in s.get("hotspots", [])]
        g, beds = s.get("weekly_growth", 1), max(s.get("ward_occupancy", 0), s.get("icu_occupancy", 0))
        if hot:
            alerts.append((sit["sender"], f"Hotspot: {', '.join(hot)}"))
        elif beds >= 0.75:
            which = "ICU" if s.get("icu_occupancy", 0) >= s.get("ward_occupancy", 0) else "Ward"
            alerts.append((sit["sender"], f"{which} beds {beds:.0%} full"))
        elif g >= 1.2 and s.get("rate_per_100k", 0) >= 4:
            alerts.append((sit["sender"], f"Cases up: {g:.1f}× last week"))
    if pol:
        label = pol["data"].get("label", "")
        iso = ", ".join(cfg.ZONES[int(z)]["name"] for z in pol["data"].get("isolated_zones", []))
        reason = "; ".join(ctx["decisions"].get(pol["day"], []))
        result = f"The Coordinator decided: {label}" + (f", isolate {iso}" if iso else "") + \
                 (f" ({reason})" if reason else "") + ". The MOH asked every PHI team to enforce it."
        return _episode("policy", "Cases are changing: the Coordinator decides", alerts, "solved", result,
                        f"✓ {label}", rs)
    if alerts and not ctx["coordinated"]:
        return _episode("policy", "Surveillance warns the Coordinator", alerts, "unsolved",
                        "Nobody acts on the warning, because coordination is switched off.", "✗ No action", rs)
    if alerts:
        return _episode("policy", "Surveillance warns the Coordinator", alerts, "info",
                        "The Coordinator keeps the current rules: it committed to them for at least 14 days, "
                        "or they already match the situation.", "Rules unchanged", rs)
    return _episode("policy", "Weekly situation report", [], "info",
                    "Surveillance sent its weekly report to the Coordinator. No action needed.", "", rs)


def _ep_vaccines(rs, scale, ctx):
    req = next((r for r in rs if r["data"].get("action") == "allocate-doses"), None)
    props = [r for r in rs if r["performative"] == "PROPOSE"]
    done = next((r for r in rs if r["data"].get("type") == "vaccination-done"), None)
    rejected = any(r["performative"] == "REJECT_PROPOSAL" for r in rs)
    hot = [int(z) for z in (req["data"].get("hotspots", []) if req else [])]
    moh = req["sender"] if req else next((r["receiver"] for r in rs if r["sender"].startswith("Vaccination")), "MOH")
    total = sum(props[0]["data"]["allocation"].values()) * scale if props else 0

    def share(r):
        alloc = {int(k): v for k, v in r["data"]["allocation"].items()}
        return sum(alloc.get(z, 0) for z in hot) / (sum(alloc.values()) or 1)

    alerts = [(moh, "Hotspots need more doses" if rejected else f"Only {total:,} doses this week")]
    acc = next((r for r in rs if r["performative"] == "ACCEPT_PROPOSAL"), None)
    given = (done["data"].get("doses", 0) * scale) if done else 0
    rounds = max((r["data"].get("round", 1) for r in props), default=1)
    if acc and hot:
        result = (f"The MOH and the Vaccination agent negotiated for {_plural(rounds, 'round')}: hotspots get "
                  f"{share(acc):.0%} of the doses (first offer {share(props[0]):.0%}). {given:,} people vaccinated.")
        short = f"✓ Deal: hotspots {share(acc):.0%}"
    else:
        result = f"Doses shared by population. {given:,} people vaccinated, oldest first."
        short = f"✓ {given:,} vaccinated"
    return _episode("vaccines", "Sharing this week's vaccine", alerts, "solved", result, short, rs)


def _ep_news(rs, scale, ctx):
    home = sum(r["data"].get("type") == "discharge" for r in rs) * scale
    died = sum(r["data"].get("type") == "death" for r in rs) * scale
    result = f"Hospitals told the MOH that {home:,} patients recovered and went home" + \
             (f" and {died:,} died" if died else "") + "."
    return _episode("hospital-news", "Hospitals report to the MOH", [], "info", result, "", rs)


def _ep_other(rs, scale, ctx):
    return _episode("other", "Other messages", [], "info", f"{len(rs):,} other messages.", "", rs)


BUILDERS = {"testing": _ep_testing, "cases": _ep_cases, "tracing": _ep_tracing, "beds": _ep_beds,
            "icu": _ep_icu, "policy": _ep_policy, "vaccines": _ep_vaccines, "hospital-news": _ep_news,
            "other": _ep_other}


def day_episodes(records: list[dict], scale: int, ctx: dict) -> list[dict]:
    conv_kind: dict[str, str] = {}
    by_kind: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        k = conv_kind.setdefault(r["conversation"], _kind(r))
        by_kind[k].append(r)
    return [BUILDERS[k](by_kind[k], scale, ctx) for k in ORDER if by_kind.get(k)]


def live_payload(res) -> dict:
    _CTX.home = res.home_zone                     # citizens are drawn as their home area
    ts = res.timeseries
    n_days = len(ts)
    by_day: dict[int, list[dict]] = defaultdict(list)
    if not res.messages.empty:
        for r in res.messages.to_dict("records"):
            by_day[int(r["day"])].append(r)
    decisions: dict[int, list[str]] = defaultdict(list)
    if not res.decisions.empty:
        for d in res.decisions.itertuples():
            decisions[int(d.day)].append(d.reason)
    ctx = {"coordinated": res.settings.coordinated, "decisions": decisions,
           "qcs": [a["name"] for a in res.agents if a["type"] == "qc"]}
    days = [day_episodes(by_day.get(d, []), res.scale, ctx) for d in range(n_days)]
    # the user's own changes come first on their day: the new agent introduces itself
    for change in reversed(res.interventions):
        d = change["day"]
        if 0 <= d < n_days:
            ok = change["agent"] is not None
            says = ("Doses doubled from today" if change["key"] == "doses" else "I'm new: joining today") if ok else ""
            days[d].insert(0, {"kind": "intervention", "title": "You stepped in",
                               "alerts": [{"agent": node_of(change["agent"]), "says": says}] if ok else [],
                               "status": "solved" if ok else "unsolved",
                               "result": change["text"] + (". It joins the same protocols as the other agents "
                                                           "from today." if ok and change["key"] != "doses" else "."),
                               "short": "✓ Ready to help" if ok else "", "msgs": [], "user": True})
    totals = [len(by_day.get(d, [])) for d in range(n_days)]

    active_cols = ["exposed", "presymptomatic", "asymptomatic", "mild", "severe", "critical"]
    context = [{
        "policy": row.policy, "isolated": row.isolated_zones,
        "active": int(sum(getattr(row, c) for c in active_cols)) * res.scale,
        "confirmed": int(row.confirmed) * res.scale, "dead": int(row.dead) * res.scale,
        "ward": f"{int(row.ward_used) * res.scale:,}/{int(row.ward_capacity) * res.scale:,}",
        "icu": f"{int(row.icu_used) * res.scale:,}/{int(row.icu_capacity) * res.scale:,}",
    } for row in ts.itertuples(index=False)]

    def first(pred) -> int | None:
        return next((d for d in range(n_days) if any(pred(e) for e in days[d])), None)

    jumps = [(label, day) for label, day in [
        ("First confirmed case", first(lambda e: e["kind"] == "cases")),
        ("First contact tracing", first(lambda e: e["kind"] == "tracing")),
        ("First patient needing a bed", first(lambda e: e["kind"] == "beds")),
        ("A hospital is full", first(lambda e: e["kind"] == "beds" and any(a["says"].startswith("Full") for a in e["alerts"]))),
        ("Patients without a bed", first(lambda e: e["status"] in ("partly", "unsolved") and e["kind"] in ("beds", "icu"))),
        ("ICU transfer", first(lambda e: e["kind"] == "icu")),
        ("First policy decision", first(lambda e: e["kind"] == "policy" and e["status"] == "solved")),
        ("First vaccine negotiation", first(lambda e: e["kind"] == "vaccines")),
    ] if day is not None]
    jumps += [(f"You stepped in: {cfg.INTERVENTIONS.get(c['key'], c['key']).lower()}", c["day"])
              for c in res.interventions if c["day"] < n_days]
    jumps.sort(key=lambda j: j[1])
    return {"days": days, "totals": totals, "context": context, "jumps": jumps, "scale": res.scale}


# ---------------------------------------------------------------- html
def render_html(res, start_day: int = 0) -> str:
    payload = {"nodes": build_nodes(res.agents), "width": WIDTH, "height": HEIGHT, "roles": ROLES,
               "startDay": start_day}
    payload.update(live_payload(res))
    payload.update(map_payload(res))
    data = json.dumps(payload, default=_json_default).replace("</", "<\\/")
    return TEMPLATE.read_text(encoding="utf-8").replace("__PAYLOAD__", data)


def _json_default(o):
    if hasattr(o, "item"):
        return o.item()
    return str(o)
