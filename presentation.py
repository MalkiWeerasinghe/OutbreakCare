"""OutbreakCare presentation: full-screen slides shown before the demonstration.

Opened from the sidebar ("🎬 Presentation"). The last slide's
"Start demonstration" button closes the slides and shows the dashboard,
so the talk and the demo can be recorded in one video.
"""
import streamlit as st

AUTHOR = "Weerasingha K.G.M.B."
INDEX_NO = "235544P"


def _bullets(items):
    return "<ul class='pr-list'>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def _flow(steps):
    """steps: list of (icon, text). Large numbered boxes joined by arrows."""
    boxes = "<span class='pr-arrow'>➜</span>".join(
        f"<div class='pr-box{' pr-box-alt' if i % 2 else ''}'>"
        f"<div class='pr-step-no'>{i + 1}</div><div class='pr-box-icon'>{icon}</div>"
        f"<div class='pr-box-text'>{text}</div></div>"
        for i, (icon, text) in enumerate(steps))
    return f"<div class='pr-flow'>{boxes}</div>"


def _grid(cards, cols=3, compact=False):
    if compact:     # icon beside the title, smaller text: fits 12 cards on one slide
        items = "".join(f"<div class='pr-card pr-compact'><div class='pr-card-title'><span>{icon}</span>{title}</div>"
                        f"<div class='pr-card-text'>{text}</div></div>" for icon, title, text in cards)
    else:
        items = "".join(f"<div class='pr-card'><div class='pr-card-icon'>{icon}</div>"
                        f"<div class='pr-card-title'>{title}</div><div class='pr-card-text'>{text}</div></div>"
                        for icon, title, text in cards)
    return f"<div class='pr-grid' style='grid-template-columns: repeat({cols}, 1fr)'>{items}</div>"


def _stats(items):
    """items: list of (label, without coordination, with coordination, change)."""
    cards = "".join(
        f"<div class='pr-stat'><div class='pr-stat-label'>{label}</div>"
        f"<div class='pr-stat-row'><span class='pr-stat-off'>{off}</span><span class='pr-stat-arrow'>➜</span>"
        f"<span class='pr-stat-on'>{on}</span></div><div class='pr-stat-change'>{change}</div></div>"
        for label, off, on, change in items)
    key = ("<div class='pr-key'><span class='pr-stat-off'>Without coordination</span>"
           "<span class='pr-stat-arrow'>➜</span><span class='pr-key-on'>Coordinated multi-agent response</span></div>")
    return f"{key}<div class='pr-stats'>{cards}</div>"


SLIDES = [
    # 1 ---------------------------------------------------------------------
    {"kind": "title", "html": f"""
        <div class='pr-emoji'>🦠</div>
        <div class='pr-title-big'>OutbreakCare</div>
        <div class='pr-subtitle'>Multi-Agent System for Infectious Disease Outbreak Response</div>
        <div class='pr-tagline'>Example: COVID-19 (Delta) in the Colombo DS Division, Sri Lanka</div>
        <div class='pr-author'>{AUTHOR} &nbsp;·&nbsp; {INDEX_NO}<br>
        <span>CM 3630 - Multi-Agent Systems · Mesa · Python · Streamlit</span></div>"""},
    # 2 ---------------------------------------------------------------------
    {"title": "The Problem", "html": _bullets([
        "An outbreak <b>spreads faster than one central office can react</b>: cases appear in "
        "many areas at the same time.",
        "Responding needs <b>many separate organisations</b>: testing labs, the MOH, PHI teams, "
        "ambulances, hospitals, isolation centres and vaccination.",
        "Each has <b>limited capacity</b> (tests, beds, tracing teams, vaccines) and "
        "<b>only partial information</b>; nobody sees the people infected without symptoms.",
        "Without coordination, <b>hospitals overflow, contacts are not traced</b> and patients "
        "die without a bed.",
    ])},
    # 3 ---------------------------------------------------------------------
    {"title": "The Solution", "html": _bullets([
        "<b>OutbreakCare</b> - a multi-agent system where each health organisation is an "
        "<b>autonomous agent</b> with its own goal and capacity.",
        "Agents <b>notice problems locally</b> and solve them by <b>sending messages</b>: "
        "requesting tests, bidding for patients, tracing contacts, negotiating vaccines.",
        "A <b>BDI Regional Coordinator</b> watches the whole division and changes the policy "
        "or isolates hotspot areas.",
        "Simulated on a <b>synthetic population of about 7,100 citizen agents</b> "
        "(1 agent = 50 residents) across 9 areas.",
        "<b>Works for any infectious disease</b>: a new disease only needs new parameters.",
    ])},
    # 4 ---------------------------------------------------------------------
    {"title": "Agents", "html": _grid([
        ("🧍", "Citizens", "About 7,100 agents: move, get infected, ask for tests, call ambulances."),
        ("🔬", "Testing Lab", "PCR and rapid tests with limited daily capacity; reports results."),
        ("🏢", "MOH Office", "Tracks cases by area, assigns contact tracing, sends mild cases to care centres."),
        ("🕵️", "PHI Teams", "Trace contacts and send them to quarantine or home quarantine."),
        ("🚑", "Ambulances", "Find a hospital bed for severe patients using Contract Net."),
        ("🏥", "Hospitals", "Bid for patients with free beds; move critical patients to ICU."),
        ("🏠", "Care & Quarantine Centres", "Isolate mild cases and traced contacts away from families."),
        ("💉", "Vaccination", "Negotiates the weekly dose split with the MOH; over-60s first."),
        ("📊", "Surveillance", "Works out trends, hotspots and bed pressure; posts to the blackboard."),
        ("📨", "Message Agent", "Delivers and logs every FIPA ACL message."),
        ("🧠", "Regional Coordinator", "BDI agent: sets the area-wide policy and isolates hotspots."),
        ("➕", "Open system", "New agents (a hospital, a PHI team) can join during the outbreak."),
    ], cols=4, compact=True)},
    # 5 ---------------------------------------------------------------------
    {"title": "MAS Features", "html": _grid([
        ("📨", "Communication", "FIPA ACL speech acts (REQUEST, INFORM, CFP, PROPOSE, AGREE, "
               "REFUSE…) through the Message agent, plus a shared blackboard."),
        ("🤝", "Cooperation - Contract Net", "An ambulance announces a patient, hospitals bid with "
               "free beds and distance, the best bid wins."),
        ("⚖️", "Negotiation", "MOH and Vaccination agree on the weekly dose split by "
               "constraint relaxation."),
        ("🧭", "Coordination", "BDI coordinator: beliefs, desires and intentions; hierarchical "
               "orders Coordinator → MOH → PHIs."),
        ("📇", "Directory facilitator", "Agents find each other by service, so new agents join "
               "the protocols automatically."),
        ("🌊", "Emergent behaviour", "The epidemic curve and hospital overload come from many "
               "small interactions, not from one agent."),
    ])},
    # 6 ---------------------------------------------------------------------
    {"title": "Multi-Agent System Architecture", "html": _grid([
        ("🙋", "Request agents", "MOH Office, PHI teams, ambulances - they ask for services."),
        ("🏗️", "Resource agents", "Labs, hospitals, care and quarantine centres, vaccination - "
               "they provide limited services."),
        ("🧠", "Coordinator", "Regional Coordinator (BDI) - decides the policy for the whole division."),
        ("🛠️", "Support agents", "Message agent, Surveillance and the directory facilitator."),
    ], cols=4) + "<div class='pr-note'><b>Request - Resource - Coordinator architecture</b> with a "
                 "Message agent. <b>Hybrid</b>: central coordination for policy, peer-to-peer Contract "
                 "Net for beds. A shared <b>ontology</b> defines health states, placements, policies and "
                 "protocols.</div>"},
    # 7 ---------------------------------------------------------------------
    {"title": "Results - Does Coordination Help?", "html": _stats([
        ("Total infections", "337,400", "211,950", "37% fewer"),
        ("Deaths", "7,750", "2,800", "64% fewer"),
        ("Most sick at once", "211,850", "53,800", "75% lower peak"),
        ("Patient-days without a bed", "102,600", "9,150", "91% fewer"),
    ]) + "<div class='pr-note'>Same outbreak, random seed and resources · with coordination: "
         "154,950 contacts traced · 478 Contract Net rounds</div>"},
    # 8 ---------------------------------------------------------------------
    {"title": "Technology Overview", "html": _bullets([
        "<b>Programming framework:</b> Mesa 3 for agent-based modelling and simulation "
        "(Model, Agent, AgentSets, DataCollector).",
        "<b>Our own MAS layer on top of Mesa:</b> FIPA ACL messaging, blackboard, directory "
        "facilitator, Contract Net, negotiation and the BDI coordinator.",
        "<b>Visualisation framework:</b> Streamlit dashboard with an animated map replay and "
        "Plotly charts.",
        "<b>Language:</b> Python.",
    ])},
    # 9 ---------------------------------------------------------------------
    {"kind": "demo", "html": """
        <div class='pr-emoji'>🎬</div>
        <div class='pr-title-big'>Demonstration</div>
        <div class='pr-subtitle'>Let's watch the agents handle an outbreak</div>"""},
]

CSS = """
<style>
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
[data-testid="stExpandSidebarButton"], header[data-testid="stHeader"] { display: none !important; }
.block-container { max-width: 1150px; padding-top: 1.5rem !important; }
.pr-slide {
    position: relative; overflow: hidden; min-height: 540px;
    background: #FFFFFF; border-radius: 22px; padding: 2.6rem 3.2rem;
    box-shadow: 0 10px 40px rgba(14,61,126,0.12); border: 1px solid #E3E8F0;
}
/* angled bars in the corners */
.pr-slide::before, .pr-slide::after { content: ""; position: absolute; z-index: 0; }
.pr-slide::before { width: 300px; height: 34px; right: 120px; top: 0;
    background: linear-gradient(90deg, #1757ac, #257de0); transform: skewX(-40deg); }
.pr-slide::after { width: 260px; height: 34px; right: -30px; bottom: 0;
    background: linear-gradient(90deg, #0e3d7e, #1757ac); transform: skewX(-40deg); }
.pr-slide.pr-dark { background: linear-gradient(120deg, #0e3d7e 0%, #1757ac 60%, #257de0 100%); border: none; }
.pr-slide.pr-dark::before, .pr-slide.pr-dark::after { background: #FFFFFF; opacity: .9; }
.pr-slide > * { position: relative; z-index: 1; }
.pr-center { display: flex; flex-direction: column; align-items: center; justify-content: center;
    text-align: center; min-height: 460px; }
.pr-heading { font-size: 2.6rem; font-weight: 800; letter-spacing: -0.02em; margin: 0.6rem 0 1.4rem;
    color: #1757ac; }
.pr-title-big { font-size: 4.2rem; font-weight: 800; letter-spacing: -0.03em; line-height: 1.05; color: #FFFFFF; }
.pr-emoji { font-size: 4rem; margin-bottom: 0.6rem; }
.pr-subtitle { font-size: 1.5rem; font-weight: 600; color: #FFFFFF; margin-top: 0.7rem; }
.pr-tagline { font-size: 1.1rem; color: rgba(255,255,255,.85); margin-top: 0.5rem; font-weight: 500; }
.pr-author { margin-top: 2.4rem; font-size: 1.25rem; font-weight: 700; color: #FFFFFF; }
.pr-author span { font-size: 0.95rem; font-weight: 500; color: rgba(255,255,255,.8); }
.pr-list { font-size: 1.5rem; line-height: 1.5; color: #1E293B; padding-left: 1.4rem; }
.pr-list li { margin-bottom: 0.95rem; font-size: 1.45rem; line-height: 1.5; }
.pr-list li::marker { color: #257de0; }
.pr-grid { display: grid; gap: 1rem; }
.pr-card { background: #F6F9FD; border: 1px solid #E3E8F0; border-top: 4px solid #257de0;
    border-radius: 14px; padding: 0.9rem 1.05rem; }
.pr-card-icon { font-size: 1.7rem; }
.pr-card-title { font-weight: 700; font-size: 1.1rem; color: #0e3d7e; margin: 0.2rem 0; }
.pr-card-text { font-size: 0.96rem; color: #334155; line-height: 1.4; }
.pr-grid:has(.pr-compact) { gap: 0.75rem; }
.pr-compact { padding: 0.6rem 0.85rem; border-top-width: 3px; }
.pr-compact .pr-card-title { display: flex; align-items: center; gap: 0.45rem; font-size: 1.02rem; margin: 0 0 0.2rem; }
.pr-compact .pr-card-title span { font-size: 1.35rem; }
.pr-compact .pr-card-text { font-size: 0.88rem; line-height: 1.35; }
.pr-flow { display: flex; align-items: stretch; justify-content: space-between; gap: 0.5rem;
    margin: 3.2rem 0 1rem 0; }
.pr-box { flex: 1; position: relative; min-height: 290px; display: flex; flex-direction: column;
    align-items: center; justify-content: center; background: #1757ac; color: #FFFFFF;
    border-radius: 18px; padding: 2.2rem 0.8rem 1.6rem 0.8rem; text-align: center;
    box-shadow: 0 8px 22px rgba(23,87,172,0.28); }
.pr-box-alt { background: #DCEBFC; color: #0e3d7e; box-shadow: 0 8px 22px rgba(23,87,172,0.15); }
.pr-step-no { position: absolute; top: -18px; left: 50%; transform: translateX(-50%);
    width: 38px; height: 38px; border-radius: 50%; background: #FFFFFF; color: #1757ac;
    border: 3px solid #1757ac; font-weight: 800; font-size: 1.05rem;
    display: flex; align-items: center; justify-content: center; }
.pr-box-icon { font-size: 3.4rem; margin-bottom: 0.9rem; }
.pr-box-text { font-size: 1.3rem; font-weight: 700; line-height: 1.4; }
.pr-arrow { font-size: 2.2rem; color: #1757ac; align-self: center; }
.pr-stats { display: grid; grid-template-columns: repeat(2, 1fr); gap: 0.8rem; margin-top: 0.2rem; }
.pr-stat { background: #F6F9FD; border: 1px solid #E3E8F0; border-left: 5px solid #257de0;
    border-radius: 14px; padding: 0.7rem 1.2rem; }
.pr-stat-label { font-size: 1.05rem; font-weight: 700; color: #0e3d7e; }
.pr-stat-row { display: flex; align-items: baseline; gap: 0.8rem; margin: 0.1rem 0 0; }
.pr-stat-off { font-size: 1.7rem; font-weight: 700; color: #c4501a; }
.pr-stat-arrow { font-size: 1.3rem; color: #94A3B8; }
.pr-stat-on { font-size: 2.05rem; font-weight: 800; color: #1757ac; }
.pr-key { display: flex; align-items: baseline; gap: 0.6rem; margin: -0.7rem 0 0.8rem; font-size: 1.05rem; }
.pr-key .pr-stat-off { font-size: 1.05rem; }
.pr-key-on { font-weight: 800; color: #1757ac; }
.pr-stat-change { font-size: 1rem; font-weight: 600; color: #00866b; }
.pr-note { margin-top: 1.2rem; font-size: 1rem; color: #475569; background: #EEF4FD;
    border-radius: 12px; padding: 0.8rem 1rem; border: 1px solid #DCEBFC; }
.pr-counter { text-align: center; color: #64748B; font-weight: 600; padding-top: 0.55rem; }
</style>
"""


def open_presentation():
    st.session_state["presenting"] = True
    st.session_state["slide"] = 0


def _go(offset):
    st.session_state["slide"] = max(0, min(len(SLIDES) - 1, st.session_state.get("slide", 0) + offset))


def _exit_presentation():
    st.session_state["presenting"] = False


def render_presentation():
    st.markdown(CSS, unsafe_allow_html=True)
    i = st.session_state.get("slide", 0)
    slide = SLIDES[i]
    if slide.get("kind") in ("title", "demo"):
        body, cls = f"<div class='pr-center'>{slide['html']}</div>", "pr-slide pr-dark"
    else:
        body, cls = f"<div class='pr-heading'>{slide['title']}</div>{slide['html']}", "pr-slide"
    st.markdown(f"<div class='{cls}'>{body}</div>", unsafe_allow_html=True)

    st.write("")
    c1, c2, c3 = st.columns([1, 2, 1])
    c1.button("← Back", on_click=_go, args=(-1,), disabled=i == 0, width="stretch", key="pr_back")
    c2.markdown(f"<div class='pr-counter'>{i + 1} / {len(SLIDES)}</div>", unsafe_allow_html=True)
    if i == len(SLIDES) - 1:
        c3.button("▶ Start demonstration", on_click=_exit_presentation, type="primary",
                  width="stretch", key="pr_start")
    else:
        c3.button("Next →", on_click=_go, args=(1,), type="primary", width="stretch", key="pr_next")
    st.button("✕ Exit presentation", on_click=_exit_presentation, key="pr_exit")
