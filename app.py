"""OutbreakCare dashboard.  Run with:  streamlit run app.py"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from charts import (AQUA, BLUE, GRID, INK, INK2, NEUTRAL, ORANGE, SEQ_BLUE, add_policy_bands,
                    map_figure, style)
from outbreakcare import SimulationSettings, run_simulation
from outbreakcare import config as cfg

st.set_page_config(page_title="OutbreakCare - COVID-19 MAS", page_icon="🦠", layout="wide")

PLAY_INTERVAL = 0.6   # seconds between animation frames
PLAY_STEP = 1         # days advanced per frame


@st.cache_data(show_spinner=False)
def simulate(settings: SimulationSettings):
    return run_simulation(settings)


# ---- sidebar ---------------------------------------------------------------
st.sidebar.title("🦠 OutbreakCare")
st.sidebar.caption("Multi-Agent System for COVID-19 outbreak response")
with st.sidebar.form("settings"):
    variant = st.selectbox("COVID-19 variant", list(cfg.VARIANTS), index=1)
    days = st.slider("Days to simulate", 60, 240, 150, 10)
    seed_zone = st.selectbox("First cases appear in", range(len(cfg.ZONES)),
                             index=cfg.PETTAH_MARKET_ZONE,
                             format_func=lambda z: f"{cfg.ZONES[z]['name']} ({cfg.ZONES[z]['code']})")
    seed_cases = st.slider("Initial cases (agents)", 1, 30, 8)
    coordinated = st.toggle("Agents coordinate (MAS response)", value=True,
                            help="Off: no contact tracing, no coordinator policy, ambulances go to the "
                                 "nearest hospital without Contract Net.")
    compliance = st.slider("Public compliance with rules", 0.0, 1.0, 0.75, 0.05)
    test_seeking = st.slider("Symptomatic people who get tested", 0.0, 1.0, 0.60, 0.05)
    vaccination = st.toggle("Vaccination programme", value=True)
    vacc_start = st.slider("Vaccination starts on day", 0, 200, 60, 5, disabled=False)
    random_seed = st.number_input("Random seed", 0, 9999, 42)
    submitted = st.form_submit_button("▶ Run simulation", type="primary", width="stretch")

settings = SimulationSettings(variant=variant, days=days, seed_cases=seed_cases, seed_zone=seed_zone,
                              compliance=compliance, test_seeking=test_seeking, coordinated=coordinated,
                              vaccination=vaccination, vaccination_start_day=vacc_start,
                              random_seed=int(random_seed))
if submitted or "result" not in st.session_state:
    with st.spinner("Agents are simulating the outbreak..."):
        st.session_state.result = simulate(settings)
        st.session_state.run_settings = settings
res = st.session_state.result
s = st.session_state.run_settings
ts = res.timeseries
scale = res.scale

# ---- header ------------------------------------------------------------------
st.title("OutbreakCare: COVID-19 response in Colombo DS Division")
st.caption(f"{cfg.AREA_NAME} · {s.variant} ({cfg.VARIANTS[s.variant].note}) · "
           f"{'Coordinated multi-agent response' if s.coordinated else 'No coordination between agents'} · "
           f"synthetic population of {len(res.home_zone):,} agents, 1 agent = {scale} residents · "
           "fictional facilities, simulated data · built with Mesa")

k = res.summary
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Total infections", f"{k['Total infections'] * scale:,}", f"{k['Attack rate']:.0%} of residents",
          delta_color="off")
c2.metric("Peak active infections", f"{k['Peak active infections'] * scale:,}")
c3.metric("Deaths", f"{k['Deaths'] * scale:,}", f"{k['Deaths outside hospital'] * scale:,} outside hospital",
          delta_color="off")
c4.metric("Days hospitals were full", k["Days with hospitals full"])
c5.metric("Messages between agents", f"{k['Messages exchanged']:,}")

tab_map, tab_epi, tab_hosp, tab_agents, tab_bdi, tab_compare = st.tabs(
    ["🗺️ Outbreak map", "📈 Epidemic", "🏥 Health system", "🤖 Agents & messages",
     "🧠 Coordinator (BDI)", "⚖️ Compare"])


# ---- map -----------------------------------------------------------------------
def day_panel(day: int, container) -> None:
    row = ts.iloc[day]
    active = int(row[["exposed", "presymptomatic", "asymptomatic", "mild", "severe", "critical"]].sum())
    container.markdown(f"### Day {day}")
    container.markdown(f"**Policy:** {row['policy']}  \n**Isolated zones:** {row['isolated_zones'] or 'none'}")
    a, b = container.columns(2)
    a.metric("Active infections", f"{active * scale:,}")
    b.metric("New today", f"{int(row['new_infections']) * scale:,}")
    a.metric("Confirmed today", f"{int(row['confirmed']) * scale:,}")
    b.metric("Deaths (total)", f"{int(row['dead']) * scale:,}")
    container.markdown("**Hospital beds (agent-scale)**")
    container.progress(min(1.0, row["ward_used"] / row["ward_capacity"]),
                       text=f"Ward {int(row['ward_used'])}/{int(row['ward_capacity'])}")
    container.progress(min(1.0, row["icu_used"] / row["icu_capacity"]),
                       text=f"ICU {int(row['icu_used'])}/{int(row['icu_capacity'])}")
    container.markdown(
        f"**Severe patients without a bed:** {int(row['untreated_severe'])}  \n"
        f"**Quarantine centre / home quarantine:** {int(row['quarantine_centre'])} / {int(row['home_quarantine'])}  \n"
        f"**Care centre / home isolation:** {int(row['care_centre'])} / {int(row['home_isolation'])}  \n"
        f"**Vaccinated:** {int(row['vaccinated']) * scale:,}")


with tab_map:
    st.caption("Schematic map of the 9 areas of Colombo DS Division. Each dot is one citizen agent "
               f"(= {scale} residents). Black symbols: ✚ hospital, ■ intermediate care centre, "
               "◆ quarantine centre, ▲ lab. Dotted orange border = zone isolated by the coordinator.")
    last_day = len(ts) - 1
    st.session_state.setdefault("playing", False)
    st.session_state.setdefault("day", min(30, last_day))
    st.session_state.day = min(st.session_state.day, last_day)   # a shorter new run
    if submitted:
        st.session_state.playing = False

    def toggle_play() -> None:
        if not st.session_state.playing and st.session_state.day >= last_day:
            st.session_state.day = 0            # play again from the start
        st.session_state.playing = not st.session_state.playing
        st.session_state.restart_timer = True

    def reset_day() -> None:
        st.session_state.playing = False
        st.session_state.day = 0
        st.session_state.restart_timer = True

    # Only this fragment reruns while playing: every tick it moves the day forward,
    # so the animation can be paused, resumed or scrubbed at any time.
    @st.fragment(run_every=PLAY_INTERVAL if st.session_state.playing else None)
    def map_view() -> None:
        if st.session_state.pop("restart_timer", False):
            st.rerun()                          # full rerun so the timer starts / stops
        if st.session_state.playing:
            if st.session_state.day >= last_day:
                st.session_state.playing = False
                st.rerun()                      # reached the end: stop the timer
            st.session_state.day = min(last_day, st.session_state.day + PLAY_STEP)

        left, right = st.columns([3, 1])
        ctrl1, ctrl2, ctrl3 = left.columns([6, 1, 1], vertical_alignment="bottom")
        ctrl1.slider("Day", 0, last_day, key="day")
        ctrl2.button("⏸ Pause" if st.session_state.playing else "▶ Play", width="stretch",
                     type="primary", on_click=toggle_play)
        ctrl3.button("⏮ Reset", width="stretch", on_click=reset_day)
        left.plotly_chart(map_figure(res, st.session_state.day), width="stretch", key="map")
        day_panel(st.session_state.day, right)

    map_view()

# ---- epidemic ---------------------------------------------------------------------
with tab_epi:
    active = ts[["exposed", "presymptomatic", "asymptomatic", "mild", "severe", "critical"]].sum(axis=1)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ts.day, y=active * scale, name="Active infections", line=dict(color=ORANGE, width=2),
                             fill="tozeroy", fillcolor="rgba(244,114,48,0.12)"))
    add_policy_bands(fig, ts)
    st.plotly_chart(style(fig, "Active infections (shaded: coordinator policy in force)", 360, "Residents"),
                    width="stretch")

    col1, col2 = st.columns(2)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ts.day, y=ts.new_infections.rolling(7, 1).mean() * scale,
                             name="True new infections", line=dict(color=ORANGE, width=2)))
    fig.add_trace(go.Scatter(x=ts.day, y=ts.confirmed.rolling(7, 1).mean() * scale,
                             name="Confirmed by lab", line=dict(color=BLUE, width=2)))
    col1.plotly_chart(style(fig, "New infections vs confirmed cases (7-day average)", ytitle="Residents per day"),
                      width="stretch")

    fig = go.Figure()
    for label, cols, colour in (("Susceptible", ["susceptible"], NEUTRAL),
                                ("Infected", ["exposed", "presymptomatic", "asymptomatic", "mild", "severe", "critical"], ORANGE),
                                ("Recovered", ["recovered"], BLUE), ("Dead", ["dead"], INK)):
        fig.add_trace(go.Scatter(x=ts.day, y=ts[cols].sum(axis=1) * scale, name=label, stackgroup="one",
                                 line=dict(width=0.5, color="white"), fillcolor=colour))
    col2.plotly_chart(style(fig, "Population by disease state (SEIR)", ytitle="Residents"), width="stretch")

    col3, col4 = st.columns(2)
    z = res.zones.drop(columns="day").T * scale
    fig = go.Figure(go.Heatmap(z=z.values, x=res.zones.day, y=z.index, colorscale=SEQ_BLUE,
                               colorbar=dict(title="Active"), hovertemplate="%{y}, day %{x}: %{z:,}<extra></extra>",
                               xgap=0, ygap=2))
    col3.plotly_chart(style(fig, "Active infections by area: how the virus travels", 360), width="stretch")

    loc = pd.Series(res.infections_by_location).sort_values()
    fig = go.Figure(go.Bar(x=loc.values * scale, y=[l.title() for l in loc.index], orientation="h",
                           marker=dict(color=BLUE, cornerradius=4), text=[f"{v / loc.sum():.0%}" for v in loc.values],
                           textposition="outside", hovertemplate="%{y}: %{x:,} infections<extra></extra>"))
    fig = style(fig, "Where infections happened", 360)
    fig.update_xaxes(title="Infections", gridcolor=GRID, showgrid=True)
    fig.update_yaxes(title="", gridcolor="rgba(0,0,0,0)")
    fig.update_layout(hovermode="closest")
    col4.plotly_chart(fig, width="stretch")

# ---- health system ---------------------------------------------------------------------
with tab_hosp:
    col1, col2 = st.columns(2)
    for col, used, cap, label in ((col1, "ward_used", "ward_capacity", "Ward beds"),
                                  (col2, "icu_used", "icu_capacity", "ICU beds")):
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=ts.day, y=ts[used], name="Occupied", line=dict(color=BLUE, width=2)))
        fig.add_trace(go.Scatter(x=ts.day, y=ts[cap], name="Capacity", line=dict(color=INK2, width=1.5, dash="dash")))
        col.plotly_chart(style(fig, f"{label} occupied (all hospitals, agent-scale)", ytitle="Beds"),
                         width="stretch")

    col3, col4 = st.columns(2)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ts.day, y=ts.untreated_severe, name="Severe/critical patients without a bed",
                             line=dict(color=ORANGE, width=2), fill="tozeroy", fillcolor="rgba(244,114,48,0.12)"))
    fig = style(fig, "Severe and critical patients without a hospital bed", ytitle="Patients (agents)")
    fig.update_layout(showlegend=False)
    col3.plotly_chart(fig, width="stretch")

    fig = go.Figure()
    for name, colname, colour in (("Quarantine centre", "quarantine_centre", BLUE),
                                  ("Home quarantine", "home_quarantine", AQUA),
                                  ("Care centre + home isolation", None, ORANGE)):
        y = ts[colname] if colname else ts.care_centre + ts.home_isolation
        fig.add_trace(go.Scatter(x=ts.day, y=y * scale, name=name, line=dict(color=colour, width=2)))
    col4.plotly_chart(style(fig, "People in quarantine and isolation", ytitle="Residents"), width="stretch")

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ts.day, y=ts.tests * scale, name="Tests per day", line=dict(color=BLUE, width=2)))
    fig = style(fig, "Tests run by the laboratory agent", 280, "Tests")
    fig.update_layout(showlegend=False)
    st.plotly_chart(fig, width="stretch")

# ---- agents & messages ------------------------------------------------------------------
AGENT_ROSTER = pd.DataFrame([
    ("Citizen", f"{len(res.home_zone):,}", "Population", "Simple reflex",
     "Moves home/work/school/market, gets infected, seeks test, calls ambulance, follows rules"),
    ("MOH Office", "1", "Request", "Model + goal-based",
     "Tracks cases by zone, assigns tracing, sends cases to care centre, negotiates vaccines"),
    ("Public Health Inspector", str(cfg.N_PHI), "Request", "Goal-based",
     "Traces contacts (limited capacity), requests quarantine beds and tests"),
    ("Ambulance", str(cfg.N_AMBULANCES), "Request", "Goal-based",
     "Contract Net manager: CFP to hospitals, accepts the best bid"),
    ("Testing Lab", str(len(cfg.LABS)), "Resource", "Model-based", "PCR (next day) and rapid antigen tests, reports results"),
    ("Hospital", str(len(cfg.HOSPITALS)), "Resource", "Utility-based",
     "Bids for patients (free beds, distance), ICU transfers via Contract Net"),
    ("Intermediate Care Centre", str(len(cfg.INTERMEDIATE_CARE_CENTRES)), "Resource", "Reactive",
     "Isolates mild confirmed cases away from households"),
    ("Quarantine Centre", str(len(cfg.QUARANTINE_CENTRES)), "Resource", "Reactive", "Holds traced contacts for 14 days"),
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
        st.markdown("**Message log** (agent-to-agent; citizen messages are counted but not listed)")
        msgs = res.messages
        if msgs.empty:
            st.info("No messages logged.")
        else:
            f1, f2, f3 = st.columns(3)
            perf = f1.multiselect("Performative", sorted(msgs.performative.unique()))
            agent = f2.text_input("Agent name contains", "")
            drange = f3.slider("Days", 0, int(msgs.day.max()), (0, min(20, int(msgs.day.max()))))
            view = msgs[(msgs.day >= drange[0]) & (msgs.day <= drange[1])]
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
        from dataclasses import replace
        with st.spinner("Running both scenarios..."):
            st.session_state.compare = (simulate(replace(s, coordinated=True)),
                                        simulate(replace(s, coordinated=False)))
    if "compare" in st.session_state:
        on, off = st.session_state.compare
        rows = []
        for metric in on.summary:
            a, b = off.summary[metric], on.summary[metric]
            scaled = metric in ("Total infections", "Peak active infections", "Deaths", "Deaths outside hospital",
                                "Confirmed cases", "Contacts traced", "Vaccinated")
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
        fig.add_trace(go.Scatter(x=on.timeseries.day, y=on.timeseries.untreated_severe, name="Coordinated MAS",
                                 line=dict(color=BLUE, width=2)))
        fig.add_trace(go.Scatter(x=off.timeseries.day, y=off.timeseries.untreated_severe, name="No coordination",
                                 line=dict(color=ORANGE, width=2)))
        st.plotly_chart(style(fig, "Severe/critical patients without a bed", ytitle="Patients (agents)"),
                        width="stretch")
