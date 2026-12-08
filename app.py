"""OutbreakCare dashboard.  Run with:  streamlit run app.py"""

from __future__ import annotations

from dataclasses import replace

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import agent_flow
from presentation import open_presentation, render_presentation
from charts import BLUE, GRID, ORANGE, style
from outbreakcare import SimulationSettings, run_simulation
from outbreakcare import config as cfg

st.set_page_config(page_title="OutbreakCare - Outbreak Response MAS", page_icon="🦠", layout="wide")

st.markdown("""
<style>
  .block-container { padding-top: 4rem; }
  /* header banner */
  .oc-hero { background: linear-gradient(120deg, #0e3d7e 0%, #1757ac 55%, #257de0 100%);
             border-radius: 16px; padding: 22px 28px 20px; color: #fff; margin-bottom: 6px;
             box-shadow: 0 6px 20px rgba(14, 61, 126, .18); }
  .oc-hero h1 { color: #fff; font-size: 1.9rem; font-weight: 700; margin: 0 0 4px; padding: 0; line-height: 1.2; }
  .oc-hero p { color: rgba(255,255,255,.85); margin: 0 0 14px; font-size: .98rem; }
  .oc-chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .oc-chip { background: rgba(255,255,255,.14); border: 1px solid rgba(255,255,255,.25); border-radius: 999px;
             padding: 3px 12px; font-size: .82rem; color: #fff; white-space: nowrap; }
  .oc-chip b { font-weight: 600; }
  .oc-chip.off { background: rgba(244,114,48,.9); border-color: transparent; }
  .oc-foot { color: #888; font-size: .78rem; margin: 2px 0 4px 4px; }
  /* sidebar */
  .oc-brand { display: flex; align-items: center; gap: 10px; margin: -8px 0 2px; }
  .oc-brand .logo { width: 38px; height: 38px; border-radius: 10px; display: flex; align-items: center;
                    justify-content: center; font-size: 22px;
                    background: linear-gradient(135deg, #1757ac, #257de0); }
  .oc-brand .name { font-size: 1.35rem; font-weight: 700; color: #191919; line-height: 1.1; }
  .oc-brand .tag { font-size: .78rem; color: #666; }
  .oc-group { font-size: .72rem; font-weight: 700; letter-spacing: .08em; color: #1757ac;
              text-transform: uppercase; margin: 18px 0 2px; padding-top: 10px; border-top: 1px solid #e3e8f0; }
  /* tabs */
  .stTabs [role="tablist"] { gap: 6px; }
  .stTabs [data-testid="stTab"] { padding: 8px 16px; border-radius: 10px 10px 0 0; }
  .stTabs [data-testid="stTab"] p { font-size: 1rem; font-weight: 600; }
  .stTabs [data-testid="stTab"][aria-selected="true"] { background: #eef4fd; }
  /* cards made with st.container(border=True) */
  [data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) {
      box-shadow: 0 2px 10px rgba(25, 25, 25, .05); }
</style>
""", unsafe_allow_html=True)


# Presentation mode (opened from the sidebar): show only the slides.
if st.session_state.get("presenting"):
    render_presentation()
    st.stop()


@st.cache_resource
def _runs() -> dict:
    """Finished runs, shared by every browser session; the app only reads them. (st.cache_data
    cannot be used: it forbids updating the progress bar from inside the cached call.)"""
    return {}


def simulate(settings: SimulationSettings, label: str = "Agents are simulating the outbreak"):
    """Run a simulation once per settings, with a progress bar while a new run is computed."""
    runs, key = _runs(), repr(settings)       # the repr lists every setting
    if key not in runs:
        bar = st.empty()

        def on_day(day: int, days: int) -> None:
            if day % 5 == 0 or day == days:
                bar.progress(day / days, f"{label}: day {day} of {days}")
        try:
            runs[key] = run_simulation(settings, on_day)
        finally:
            bar.empty()
        while len(runs) > 20:                 # keep memory bounded: drop the oldest run
            runs.pop(next(iter(runs)))
    return runs[key]


# ---- sidebar ---------------------------------------------------------------
st.sidebar.markdown(
    '<div class="oc-brand"><div class="logo">🦠</div><div><div class="name">OutbreakCare</div>'
    '<div class="tag">Multi-agent outbreak response</div></div></div>', unsafe_allow_html=True)


def group(label: str) -> None:
    st.markdown(f'<div class="oc-group">{label}</div>', unsafe_allow_html=True)


D = SimulationSettings()      # fixed values for everything the sidebar does not offer (config.py)
with st.sidebar:
    st.button("🎬 Presentation", on_click=open_presentation, width="stretch",
              help="Full-screen slides about the project, ending with the demonstration.")
    group("The outbreak")
    variant = st.selectbox("Disease scenario (example: COVID-19)", list(cfg.VARIANTS), index=1,
                           help="COVID-19 variants are the example diseases. Other diseases can be "
                                "added as new scenarios in outbreakcare/config.py.")
    seed_zone = st.selectbox("First cases appear in", range(len(cfg.ZONES)),
                             index=cfg.PETTAH_MARKET_ZONE,
                             format_func=lambda z: f"{cfg.ZONES[z]['name']} ({cfg.ZONES[z]['code']})")
    seed_people = st.slider("Initial cases (people)", 50, 1500, 400, 50,
                            help="How many residents are infected on day 0.")
    group("The response")
    coordinated = st.toggle("Agents coordinate (MAS response)", value=True,
                            help="Off: no contact tracing, no coordinator policy, ambulances go to the "
                                 "nearest hospital without Contract Net.")
    compliance = st.slider("Public compliance with rules", 0.0, 1.0, 0.75, 0.05,
                           help="Share of people who follow masks, distancing and quarantine orders.")
    doses = st.slider("Vaccine doses per week", 0, 30000, D.vaccine_doses_per_week, 1000,
                      help="0 = no vaccination programme.")
    vacc_start = st.slider("Vaccination starts on day", 0, D.days - 10, D.vaccination_start_day, 5,
                           disabled=doses == 0)

    with st.expander("🏥 Health system resources"):
        st.caption("How many agents of each kind take part. New agents join the same protocols "
                   "automatically: an extra hospital bids for patients, extra PHI teams share out the areas.")
        n_phi = st.slider("PHI teams", 1, cfg.LIMITS["phi"], D.n_phi,
                          help=f"Each Public Health Inspector team traces about {cfg.PHI_TEAM_CASES_PER_DAY} "
                               "cases a day. The 9 areas are shared out between the teams.")
        n_amb = st.slider("Ambulance units", 1, cfg.LIMITS["ambulances"], D.n_ambulances,
                          help=f"Each unit (a fleet of vehicles) can make about {cfg.AMBULANCE_UNIT_TRIPS_PER_DAY} "
                               "patient trips a day.")
        n_hosp = st.slider("Hospitals", 1, cfg.LIMITS["hospitals"], D.n_hospitals,
                           help=f"Each hospital has {D.ward_beds_per_hospital:,} ward beds and "
                                f"{D.icu_beds_per_hospital:,} ICU beds.")
        n_labs = st.slider("Testing labs", 1, cfg.LIMITS["labs"], D.n_labs,
                           help=f"Each lab runs {D.pcr_tests_per_lab:,} PCR tests a day, plus rapid antigen tests.")
        n_icc = st.slider("Care centres", 0, cfg.LIMITS["care_centres"], D.n_care_centres,
                          help=f"Each centre isolates up to {D.beds_per_care_centre:,} mild cases away from "
                               "their families.")
        n_qc = st.slider("Quarantine centres", 0, cfg.LIMITS["quarantine_centres"], D.n_quarantine_centres,
                         help=f"Each centre holds up to {D.beds_per_quarantine_centre:,} traced contacts for "
                              f"{cfg.QUARANTINE_DAYS} days.")

    st.write("")
    submitted = st.button("▶ Run simulation", type="primary", width="stretch")
    pending_note = st.empty()

settings = replace(D, variant=variant, seed_cases=max(1, round(seed_people / D.people_per_agent)),
                   seed_zone=seed_zone, compliance=compliance, coordinated=coordinated,
                   vaccination=doses > 0, vaccination_start_day=vacc_start, vaccine_doses_per_week=doses,
                   n_phi=n_phi, n_ambulances=n_amb, n_hospitals=n_hosp, n_labs=n_labs,
                   n_care_centres=n_icc, n_quarantine_centres=n_qc)
# The sidebar describes the outbreak; "step in" changes (made in the Agents at work tab) are
# added on top of it. Pressing Run starts again from the sidebar, without changes.
if submitted or "base_settings" not in st.session_state:
    st.session_state.base_settings = settings
    st.session_state.interventions = []
wanted = replace(st.session_state.base_settings, interventions=tuple(st.session_state.interventions))
if st.session_state.get("run_settings") != wanted:
    st.session_state.result = simulate(wanted)
    st.session_state.run_settings = wanted
res = st.session_state.result
s = st.session_state.run_settings
sidebar_changed = settings != st.session_state.base_settings
if sidebar_changed:
    pending_note.warning("You changed the settings. Press **Run simulation** to use them.", icon="✏️")
ts = res.timeseries
scale = res.scale

# ---- header ------------------------------------------------------------------
chips = [f"🦠 <b>COVID-19</b> · {s.variant}",
         f"📍 <b>{cfg.AREA_NAME.split(' (')[0]}</b>",
         f"👥 {len(res.home_zone) * scale:,} residents",
         f"📅 {s.days} days"]
coord_chip = ('<span class="oc-chip">🤝 Agents coordinate</span>' if s.coordinated
              else '<span class="oc-chip off">⚠️ No coordination</span>')
if s.interventions:
    chips.append(f"✋ {len(s.interventions)} change(s) during the outbreak")
st.markdown(
    '<div class="oc-hero"><h1>Multi-Agent Outbreak Response</h1>'
    '<p>Watch health agents notice problems, talk to each other and respond, day by day. '
    'Works for any infectious disease; COVID-19 in Colombo is the example.</p>'
    '<div class="oc-chips">' + "".join(f'<span class="oc-chip">{c}</span>' for c in chips) + coord_chip
    + '</div></div>', unsafe_allow_html=True)
st.markdown(f'<div class="oc-foot">{s.variant}: {cfg.VARIANTS[s.variant].note} · {len(res.home_zone):,} '
            f'citizen agents, 1 agent = {scale} residents · fictional facilities, simulated data · '
            'built with Mesa</div>', unsafe_allow_html=True)

tab_work, tab_agents, tab_bdi, tab_compare = st.tabs(
    ["🤝 Agents at work", "🤖 Agents & messages", "🧠 Coordinator (BDI)", "⚖️ Compare"])


# ---- agents at work -------------------------------------------------------------
@st.cache_data(show_spinner=False)
def flow_html(_res, settings: SimulationSettings, start_day: int) -> str:
    return agent_flow.render_html(_res, start_day)


def settings_line(st_: SimulationSettings) -> str:
    def n(k, one, many):
        return f"{k} {one if k == 1 else many}"
    zone = cfg.ZONES[st_.seed_zone]["name"]
    return (f"**This replay uses:** {st_.variant} · first cases in {zone} · "
            f"{'agents coordinate' if st_.coordinated else 'no coordination'} · "
            f"{n(st_.n_phi, 'PHI team', 'PHI teams')} · {n(st_.n_ambulances, 'ambulance unit', 'ambulance units')} · "
            f"{n(st_.n_hospitals, 'hospital', 'hospitals')} ({st_.ward_beds_per_hospital:,} ward + "
            f"{st_.icu_beds_per_hospital:,} ICU beds each) · {n(st_.n_labs, 'lab', 'labs')} · "
            f"{n(st_.n_care_centres, 'care centre', 'care centres')} · "
            f"{n(st_.n_quarantine_centres, 'quarantine centre', 'quarantine centres')} · "
            f"{st_.vaccine_doses_per_week:,} vaccine doses a week · 1 agent = {st_.people_per_agent} people")


def add_intervention() -> None:
    day, key = int(st.session_state.step_day), st.session_state.step_action
    st.session_state.interventions = sorted(st.session_state.interventions + [(day, key)])
    st.session_state.replay_start = max(0, day - 1)      # start the replay just before the change


def remove_intervention(i: int) -> None:
    items = list(st.session_state.interventions)
    items.pop(i)
    st.session_state.interventions = items


def clear_interventions() -> None:
    st.session_state.interventions = []


with tab_work:
    st.markdown("Watch the agents handle the outbreak on the map of Colombo DS Division, day by day. The dots "
                "are the citizens; hospitals, labs, centres, PHI teams and ambulances stand in their own areas, and "
                "the MOH, Coordinator, Surveillance and Vaccination agents work from the control room. Each problem "
                "starts where an agent :red[**notices it**], the agents :blue[**work on it**] by sending each other "
                "messages, and it ends :green[**solved**] (or not). Everything shown really happened in this run.")
    st.caption(settings_line(s))
    if sidebar_changed:
        st.warning("The sidebar has changed since this run. Press **▶ Run simulation** to replay the outbreak "
                   "with the new settings.", icon="✏️")

    with st.container(border=True):
        st.markdown("**🎛️ Step in during the outbreak.** Pick a day and a change. The outbreak runs again "
                    "with your change from that day, and you can watch the new agent join the others.")
        c1, c2, c3 = st.columns([2, 3, 2], vertical_alignment="bottom")
        c1.number_input("From day", 1, len(ts) - 1, min(30, len(ts) - 1), key="step_day")
        c2.selectbox("Change", list(cfg.INTERVENTIONS), format_func=cfg.INTERVENTIONS.get, key="step_action")
        c3.button("Apply and re-run", type="primary", width="stretch", on_click=add_intervention)

        if s.interventions:
            done = {(i["day"], i["key"]): i for i in res.interventions}
            for i, (day, key) in enumerate(s.interventions):
                info = done.get((day, key), {})
                ok = info.get("agent") is not None
                left, right = st.columns([6, 1], vertical_alignment="center")
                left.markdown(f"{'✅' if ok else '⚠️'} **Day {day}:** {info.get('text', cfg.INTERVENTIONS[key])}")
                right.button("Remove", key=f"rm_{i}_{day}_{key}", on_click=remove_intervention, args=(i,),
                             width="stretch")
            base = simulate(st.session_state.base_settings).summary
            now = res.summary
            m1, m2, m3, m4 = st.columns(4)
            for col, label, key_, scaled in ((m1, "Deaths", "Deaths", True),
                                              (m2, "Days hospitals were full", "Days with hospitals full", False),
                                              (m3, "Patient-days without a bed", "Patient-days without a bed", True),
                                              (m4, "Total infections", "Total infections", True)):
                f = scale if scaled else 1
                col.metric(label, f"{now[key_] * f:,}", f"{(now[key_] - base[key_]) * f:+,} vs. no changes",
                           delta_color="inverse")
            st.button("Clear all changes", on_click=clear_interventions)

    st.session_state.setdefault("replay_start", min(5, len(ts) - 1))
    st.session_state.replay_start = min(st.session_state.replay_start, len(ts) - 1)
    start = st.slider("Start the replay on day", 0, len(ts) - 1, key="replay_start",
                      help="You can also drag the day slider, or use 'Jump to…', inside the replay.")
    st.iframe(flow_html(res, s, start), height="content")

    k = res.summary
    with st.container(border=True):
        st.markdown(f"**How the outbreak ended (day {s.days})**")
        st.markdown(
            f"**{k['Total infections'] * scale:,}** residents infected ({k['Attack rate']:.0%}) · "
            f"**{k['Deaths'] * scale:,}** deaths, {k['Deaths outside hospital'] * scale:,} of them without a "
            f"hospital bed · hospitals full on **{k['Days with hospitals full']}** days · "
            f"most sick at once: {k['Peak active infections'] * scale:,}")

# ---- agents & messages ------------------------------------------------------------------
n_of = pd.Series([a["type"] for a in res.agents]).value_counts().to_dict()
AGENT_ROSTER = pd.DataFrame([
    ("Citizen", f"{len(res.home_zone):,}", "Population", "Simple reflex",
     "Moves home/work/school/market, gets infected, seeks test, calls ambulance, follows rules"),
    ("MOH Office", "1", "Request", "Model + goal-based",
     "Tracks cases by zone, assigns tracing, sends cases to care centre, negotiates vaccines"),
    ("Public Health Inspector", str(n_of.get("phi", 0)), "Request", "Goal-based",
     "Traces contacts (limited capacity), requests quarantine beds and tests"),
    ("Ambulance", str(n_of.get("ambulance", 0)), "Request", "Goal-based",
     "Contract Net manager: CFP to hospitals, accepts the best bid"),
    ("Testing Lab", str(n_of.get("lab", 0)), "Resource", "Model-based", "PCR (next day) and rapid antigen tests, reports results"),
    ("Hospital", str(n_of.get("hospital", 0)), "Resource", "Utility-based",
     "Bids for patients (free beds, distance), ICU transfers via Contract Net"),
    ("Intermediate Care Centre", str(n_of.get("icc", 0)), "Resource", "Reactive",
     "Isolates mild confirmed cases away from households"),
    ("Quarantine Centre", str(n_of.get("qc", 0)), "Resource", "Reactive", "Holds traced contacts for 14 days"),
    ("Vaccination Programme", "1", "Resource", "Negotiating", "Allocates weekly doses by negotiation, 60+ first"),
    ("Surveillance (Epidemiology)", "1", "Support", "Model-based", "Computes trend, growth, hotspots; posts to blackboard"),
    ("Message Agent", "1", "Support", "Platform service", "Routes and logs every FIPA ACL message"),
    ("Regional Coordinator (RDHS)", "1", "Coordinator", "BDI", "Decides area policy and zone isolation"),
], columns=["Agent", "Count", "Role", "Agent type", "Behaviour"])

with tab_agents:
    st.subheader("Agents in the system")
    st.dataframe(AGENT_ROSTER, hide_index=True, width="stretch")

    col1, col2 = st.columns([1, 2])
    counts = pd.Series(res.message_counts).sort_values()
    fig = go.Figure(go.Bar(x=counts.values, y=counts.index, orientation="h", marker=dict(color=BLUE, cornerradius=4),
                           text=[f"{v:,}" for v in counts.values], textposition="outside",
                           hovertemplate="%{y}: %{x:,}<extra></extra>"))
    fig = style(fig, "FIPA ACL messages by performative", 420)
    fig.update_xaxes(title="Messages", showgrid=True, gridcolor=GRID)
    fig.update_yaxes(title="", gridcolor="rgba(0,0,0,0)")
    fig.update_layout(hovermode="closest")
    col1.plotly_chart(fig, width="stretch")

    with col2:
        st.markdown("**Message log**")
        msgs = res.messages
        if msgs.empty:
            st.info("No messages logged.")
        else:
            f1, f2, f3 = st.columns(3)
            perf = f1.multiselect("Performative", sorted(msgs.performative.unique()))
            agent = f2.text_input("Agent name contains", "")
            drange = f3.slider("Days", 0, int(msgs.day.max()), (0, min(20, int(msgs.day.max()))))
            with_citizens = st.checkbox("Include messages to and from citizens", value=False)
            view = msgs[(msgs.day >= drange[0]) & (msgs.day <= drange[1])].drop(columns="data")
            if not with_citizens:
                view = view[~(view.sender.str.startswith("Citizen") | view.receiver.str.startswith("Citizen"))]
            if perf:
                view = view[view.performative.isin(perf)]
            if agent:
                view = view[view.sender.str.contains(agent, case=False) | view.receiver.str.contains(agent, case=False)]
            st.dataframe(view, hide_index=True, width="stretch", height=360)

    st.subheader("Contract Net: who won each hospital bed")
    st.caption("An ambulance (or a hospital needing ICU) sends a CFP; hospitals PROPOSE a bid "
               "(60% free beds + 40% closeness) or REFUSE; the best bid gets ACCEPT_PROPOSAL.")
    if res.cnp.empty:
        st.info("No Contract Net rounds (coordination is switched off, or no severe cases).")
    else:
        st.dataframe(res.cnp, hide_index=True, width="stretch", height=260)

    st.subheader("Vaccine negotiation (MOH and Vaccination agent)")
    st.caption("The Vaccination agent first offers doses by population. When there are hotspots, the MOH "
               "rejects and asks for a bigger hotspot share; its demand relaxes each round until they agree.")
    if res.negotiations.empty:
        st.info("No negotiation yet (vaccination off or not started).")
    else:
        neg = res.negotiations.copy()
        neg["allocation"] = neg["allocation"].apply(
            lambda a: ", ".join(f"{cfg.ZONES[int(z)]['name']}: {n}" for z, n in a.items() if n))
        st.dataframe(neg, hide_index=True, width="stretch", height=260)

# ---- coordinator ------------------------------------------------------------------------
with tab_bdi:
    col1, col2 = st.columns([1, 2])
    with col1:
        st.markdown("""
**Regional Health Coordinator: BDI agent**

- **Beliefs:** the situation from the Surveillance agent (cases per 100k, weekly growth,
  hotspot areas, ward and ICU occupancy).
- **Desires:**
  1. Protect lives: keep beds below capacity
  2. Stop transmission: growth below 1.0
  3. Minimise disruption: mildest policy that works
- **Intentions:** the committed policy level and isolated zones.
  It escalates at once, but relaxes only one step at a time,
  after at least 14 days and when the trend is falling.

| Level | Policy | Trigger |
|---|---|---|
| 0 | Normal | |
| 1 | Masks & distancing | ≥ 8 cases/100k/day |
| 2 | Schools closed / WFH | ≥ 30 /100k or beds ≥ 75% |
| 3 | Curfew / lockdown | ≥ 70 /100k or beds ≥ 95% |
""")
    with col2:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=ts.day, y=ts.policy_level, line=dict(color=BLUE, width=2, shape="hv"),
                                 name="Policy level", customdata=ts.policy,
                                 hovertemplate="Day %{x}: %{customdata}<extra></extra>"))
        fig = style(fig, "Policy level over time", 260, "Level")
        fig.update_yaxes(tickvals=[0, 1, 2, 3], ticktext=["Normal", "Masks", "Schools/WFH", "Lockdown"],
                         range=[-0.2, 3.3])
        fig.update_layout(showlegend=False)
        st.plotly_chart(fig, width="stretch")
        st.markdown("**Decisions (intentions adopted) and the beliefs behind them**")
        if res.decisions.empty:
            st.info("The coordinator took no decisions (coordination is switched off).")
        else:
            st.dataframe(res.decisions, hide_index=True, width="stretch", height=300)

# ---- compare -------------------------------------------------------------------------
with tab_compare:
    st.markdown("Runs the **same outbreak** (same settings and random seed) twice: once with the agents "
                "coordinating and once without, to show what the multi-agent coordination adds.")
    if st.button("Run comparison", type="primary"):
        st.session_state.compare = (
            s, simulate(replace(s, coordinated=True), "Run 1 of 2, with coordination"),
            simulate(replace(s, coordinated=False), "Run 2 of 2, without coordination"))
    if "compare" in st.session_state and st.session_state.compare[0] != s:
        del st.session_state.compare
        st.info("The settings have changed since the last comparison. Press **Run comparison** to compare "
                "the current scenario.")
    if "compare" in st.session_state:
        _, on, off = st.session_state.compare
        rows = []
        for metric in on.summary:
            a, b = off.summary[metric], on.summary[metric]
            scaled = metric in ("Total infections", "Peak active infections", "Deaths", "Deaths outside hospital",
                                "Confirmed cases", "Contacts traced", "Vaccinated",
                                "Patient-days without a bed")
            fmt = (lambda v: f"{v:.1%}") if isinstance(a, float) else (lambda v: f"{v * (scale if scaled else 1):,}")
            rows.append({"Metric": metric, "No coordination": fmt(a), "Coordinated MAS": fmt(b)})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

        col1, col2 = st.columns(2)
        for col, cols, title, ytitle in (
                (col1, ["exposed", "presymptomatic", "asymptomatic", "mild", "severe", "critical"], "Active infections", "Residents"),
                (col2, ["dead"], "Cumulative deaths", "Residents")):
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=on.timeseries.day, y=on.timeseries[cols].sum(axis=1) * scale,
                                     name="Coordinated MAS", line=dict(color=BLUE, width=2)))
            fig.add_trace(go.Scatter(x=off.timeseries.day, y=off.timeseries[cols].sum(axis=1) * scale,
                                     name="No coordination", line=dict(color=ORANGE, width=2)))
            col.plotly_chart(style(fig, title, ytitle=ytitle), width="stretch")
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=on.timeseries.day, y=on.timeseries.untreated_severe * scale, name="Coordinated MAS",
                                 line=dict(color=BLUE, width=2)))
        fig.add_trace(go.Scatter(x=off.timeseries.day, y=off.timeseries.untreated_severe * scale, name="No coordination",
                                 line=dict(color=ORANGE, width=2)))
        st.plotly_chart(style(fig, "Severe/critical patients without a bed", ytitle="Patients"),
                        width="stretch")
