# OutbreakCare: a Multi-Agent System for COVID-19 outbreak response

OutbreakCare simulates a COVID-19 outbreak in the **Colombo DS Division** (Colombo 01, 02 and 09–15)
of Colombo District, Sri Lanka, and shows how autonomous public-health agents **communicate,
cooperate and coordinate** to respond to it.

The population is synthetic, the health facilities are fictional and all data is simulated.
This is a teaching and simulation tool for CM3630 Multi-Agent Systems, not a forecasting tool.

## Built with

- **[Mesa](https://mesa.readthedocs.io/)** (agent-based modelling framework): `OutbreakModel` is a
  `mesa.Model` and every agent is a `mesa.Agent`. Mesa provides agent registration, the seeded
  random generator, AgentSet activation (`agents_by_type[...].do("step")`) and the `DataCollector`.
- **Our own layer on top of Mesa**: FIPA ACL messaging and the Message agent, the blackboard,
  the Contract Net Protocol, the negotiation and the BDI coordinator. Mesa has no agent
  communication standard, so these are implemented in this project.
- **Streamlit + Plotly** for the dashboard.

## Run it

From the project folder in PowerShell (using the project's virtual environment):

```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py              # interactive dashboard
python run_simulation.py          # command-line comparison: coordinated vs not
```

## The study area

The 9 areas of the Colombo DS Division are laid out as a schematic 3×3 map. Each area has
homes, workplaces, schools and a local market. Pettah also hosts the large central market,
which draws visitors from every area. The synthetic population has about 7,100 citizen agents
at the default **1 agent = 50 residents**; zone populations are illustrative approximations.

## Settings in the sidebar

The sidebar keeps only what a visitor needs: the disease scenario, where the first cases appear
and how many, whether the agents coordinate, public compliance, the weekly vaccine doses
(0 = no vaccination) and start day, and under **Health system resources** how many agents of
each kind take part:

| Setting | Range | Default |
|---|---|---|
| PHI teams (each traces 250 cases/day) | 1–9 | 3 |
| Ambulance units (each 300 trips/day) | 1–8 | 3 |
| Hospitals (750 ward + 150 ICU beds each) | 1–4 | 2 |
| Testing labs (2,500 PCR tests/day each) | 1–3 | 1 |
| Care centres (1,250 beds each) | 0–3 | 1 |
| Quarantine centres (2,000 beds each) | 0–3 | 1 |

With no care or quarantine centre the MOH and PHIs fall back to home isolation and home
quarantine. Everything else is fixed in `SimulationSettings` in `outbreakcare/config.py` and can
be changed there for experiments: 150 days, 1 agent = 50 residents, 60% of symptomatic people
get tested, random seed 42, and the capacity of each facility.

## Stepping in during the outbreak

In the **Agents at work** tab the user can make changes partway through the outbreak: open a
hospital, testing lab, care centre or quarantine centre, add a PHI team or an ambulance unit,
or double the weekly vaccine doses, each from a chosen day. The outbreak is simulated again
with the same random seed, so everything before that day is identical and the difference
afterwards is caused by the change alone. The new agent registers with the directory
facilitator and joins the existing protocols with no other changes: a new hospital starts
bidding in Contract Net, and the areas are shared out again among the PHI teams. The replay
shows the agent arriving on its day, and the tab compares deaths, days with full hospitals
and patients without a bed against the run without changes. Pressing **Run simulation**
starts again from the sidebar settings without changes.

## The agents

| Agent | Count | Role (architecture) | Agent type | What it does |
|---|---|---|---|---|
| Citizen | ~7,100 | Population | Simple reflex | Moves home → work/school → market, catches and spreads COVID-19, gets tested, calls an ambulance, follows (or ignores) rules |
| MOH Office | 1 | Request | Model + goal-based | Tracks confirmed cases by area, assigns contact tracing, sends mild cases to the care centre, negotiates vaccine doses |
| Public Health Inspector (PHI) | 1–9 (default 3) | Request | Goal-based | Traces contacts (250 cases/day each), asks the quarantine centre for beds, orders home quarantine when it is full |
| Ambulance | 1–8 (default 3) | Request | Goal-based | **Contract Net manager**: sends a CFP for a bed, accepts the best hospital bid |
| Testing Lab | 1–3 (default 1) | Resource | Model-based | PCR (90% sensitive, result next day) and rapid antigen tests (65%, same day), limited capacity; patients go to the lab with the shortest queue |
| Hospital | 1–4 (default 2) | Resource | Utility-based | Bids for patients (free beds + distance), runs its own Contract Net for ICU transfers |
| Intermediate Care Centre | 0–3 (default 1) | Resource | Reactive | Isolates mild confirmed cases away from their households |
| Quarantine Centre | 0–3 (default 1) | Resource | Reactive | Holds traced contacts for 14 days |
| Vaccination Programme | 1 | Resource | Negotiating | Agrees each week's dose allocation with the MOH, then vaccinates the over-60s first |
| Surveillance (Epidemiology) | 1 | Support | Model-based | Works out trend, weekly growth, hotspots and bed pressure; posts them to the blackboard |
| Message Agent | 1 | Support | Platform service | Delivers and logs every FIPA ACL message |
| Regional Coordinator (RDHS) | 1 | Coordinator | **BDI** | Sets the area-wide policy level and isolates hotspot areas |

## MAS concepts used (from the course)

| Concept | Where it appears |
|---|---|
| Complex system (interconnected, distributed, dynamic, uncertain) | 9 linked areas, commuting, random infections, changing bed capacity |
| Emergent behaviour | Epidemic curve, hotspots and hospital overload come from agent interactions, not from any one agent |
| PEAS / task environment | Partially observable (no one sees asymptomatic cases), stochastic, sequential, dynamic, discrete, multi-agent cooperative |
| Request / Resource / Coordinator architecture | Request agents (MOH, PHI, ambulance), resource agents (lab, hospitals, centres, vaccines), coordinator (RDHS) plus a Message agent |
| Shared ontology | [ontology.py](outbreakcare/ontology.py): health states, placements, policies, protocols |
| FIPA ACL (speech acts) | [messaging.py](outbreakcare/messaging.py): INFORM, REQUEST, AGREE, REFUSE, CFP, PROPOSE, ACCEPT/REJECT_PROPOSAL, FAILURE |
| Contract Net Protocol | Ambulances and hospitals bidding for patients; ICU transfers between hospitals ([base.py](outbreakcare/agents/base.py)) |
| Negotiation (constraint relaxation) | MOH and Vaccination agent agree on a dose split between hotspots and other areas |
| Blackboard | Shared situation picture, bed status and current policy |
| Organisational (hierarchical) coordination | Coordinator → MOH → PHIs for policy enforcement |
| BDI architecture | Regional Coordinator: beliefs (situation), desires (protect lives, stop transmission, minimise disruption), intentions (committed policy) |
| Hybrid implementation | Central coordinator for policy, peer-to-peer Contract Net for beds |

## A day in the simulation

1. **Environment:** citizens mix at home, work, school, markets and on transport, and the virus spreads.
2. **Disease:** each infected citizen moves through the COVID-19 states
   (Exposed → Presymptomatic → Mild/Asymptomatic → Severe → Critical → Recovered/Dead).
   People with symptoms ask the lab for a test.
3. **Facilities:** hospitals discharge patients and move critical ones to ICU (transferring
   them by Contract Net if their own ICU is full).
4. **Ambulances:** severe patients at home call an ambulance, which runs a Contract Net for a bed.
5. **Public health:** lab results go to the MOH. The MOH assigns tracing to the PHIs, who
   quarantine contacts. Each week the MOH and the Vaccination agent negotiate the dose split.
6. **Coordination:** the Surveillance agent posts the situation to the blackboard. The BDI
   Coordinator revises its beliefs, deliberates and, if needed, adopts a new policy and
   informs the MOH.

With **"Agents coordinate" switched off** there is no contact tracing, no care-centre
isolation, no coordinator policy and no Contract Net. Ambulances drive to the nearest
hospital and patients are turned away when it is full. Comparing the two runs shows the
value of coordination.

## COVID-19 parameters

Values are approximate figures from the literature; see [config.py](outbreakcare/config.py).

- Latent period ~3 days, presymptomatic infectious period ~2 days (incubation ~5 days)
- 30–80% of cases develop symptoms, depending on age; asymptomatic cases are ~45% as infectious
- The chance of severe disease, ICU and death rises steeply with age (4 age groups)
- Critical patients without an ICU bed have a 90% chance of dying
- Variants: Original (2020), Delta (2021, default) and Omicron (2022)
- Vaccination: 55% protection against infection and 85% against severe disease, from 14 days after the dose

### Calibration

Transmission is set per contact and weighted by location: household contacts are lower-risk
per day because they repeat every day, which gives household attack rates of about 25–40%.
In this structured population the measured early-generation reproduction number is about
**2.4 for Original** and **4.3 for Delta**. Delta stays below its literature R₀ of 5–6
because households and workplaces saturate. Under a curfew (police-enforced, at least 90%
compliance) Delta's reproduction number falls to about 1.8 before tracing and isolation
are counted.

## Project structure

```
outbreakcare/
  config.py           study area, COVID-19 parameters, health-system capacities
  ontology.py         shared ontology (states, placements, policies, protocols)
  messaging.py        FIPA ACL messages, Message agent (mesa.Agent), Blackboard
  model.py            mesa.Model: environment, transmission, daily cycle, DataCollector
  agents/
    base.py           Agent base class (extends mesa.Agent), Contract Net (manager role)
    citizen.py        Citizen agent and COVID-19 disease progression
    public_health.py  Testing Lab, MOH Office, Public Health Inspector
    facilities.py     Hospital, Intermediate Care Centre, Quarantine Centre, Ambulance
    coordination.py   Surveillance, Vaccination, BDI Regional Coordinator
app.py                Streamlit dashboard
run_simulation.py     command-line runner
```

## Limitations

- The map is schematic, and zone populations and facility capacities are illustrative.
- Each agent stands for 50 people, so small numbers (such as ICU beds) are coarse.
- Policy effects are simple contact multipliers; behaviour change is reduced to one compliance value.
- Vaccination is a single "fully vaccinated" status with no waning.
