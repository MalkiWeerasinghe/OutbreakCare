"""OutbreakModel: the environment, the daily cycle and data collection."""

from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass, field

import mesa
import numpy as np
import pandas as pd

from . import config as cfg
from .agents import (Ambulance, CareCentre, Citizen, Hospital, MOHOffice, PublicHealthInspector,
                     QuarantineCentre, RegionalCoordinator, SurveillanceAgent, TestingLab,
                     VaccinationAgent)
from .messaging import Blackboard, MessageAgent
from .ontology import (POLICY_EFFECTS, POLICY_LABELS, HealthState as H, LocationType as L,
                       Placement, PolicyLevel)

MARKET_VISIT_PROB = 0.30
PETTAH_MARKET_PROB = 0.35   # share of market visits that go to the central Pettah market
WORKPLACE_SIZE = 15
CLASS_SIZE = 35
SCHOOL_ATTENDANCE = 0.80    # share of 0-17s in school (rest are pre-school)
CURFEW_ENFORCED_COMPLIANCE = 0.90


def poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


class OutbreakModel(mesa.Model):
    """The Mesa model: owns the environment (areas, households, workplaces,
    markets), every agent, the message space and the blackboard.

    Mesa provides agent registration (`self.agents`, `self.agents_by_type`),
    the seeded random generator (`self.random`), step counting and the
    DataCollector. The daily cycle activates agent types in a fixed order.
    """

    def __init__(self, settings: cfg.SimulationSettings):
        super().__init__(seed=settings.random_seed)
        self.settings = settings
        self.variant = cfg.VARIANTS[settings.variant]
        self.day = 0

        self.bus = MessageAgent(self)
        self.intervention_log: list[dict] = []
        self.blackboard = Blackboard()
        self.blackboard.post("policy", {"level": 0, "label": POLICY_LABELS[PolicyLevel.NORMAL],
                                        "isolated_zones": []}, "init", 0)
        self.stats: dict[str, float] = defaultdict(float)
        self.cnp_records: list[dict] = []
        self.infections_by_location: dict[str, int] = defaultdict(int)

        self._build_population()
        self._build_health_system()
        self._seed_infection()

        self.datacollector: mesa.DataCollector | None = None
        self.current: dict = {}
        self.zone_history: list[list[int]] = []
        self.state_snapshots: list[np.ndarray] = []
        self.placement_snapshots: list[np.ndarray] = []

    # ------------------------------------------------------------------ setup
    def _build_population(self) -> None:
        rng = self.random
        self.citizens: list[Citizen] = []
        self.households: dict[int, list[int]] = {}
        self.zone_residents: dict[int, list[Citizen]] = defaultdict(list)
        hid = 0
        for z, zone in enumerate(cfg.ZONES):
            n = round(zone["population"] / self.settings.people_per_agent)
            made = 0
            while made < n:
                size = min(n - made, max(1, poisson(rng, cfg.HOUSEHOLD_SIZE_MEAN - 1) + 1))
                members = []
                for _ in range(size):
                    age = rng.choices(range(len(cfg.AGE_GROUPS)), weights=cfg.AGE_DISTRIBUTION)[0]
                    c = Citizen(len(self.citizens), self, age, z, hid)
                    self.citizens.append(c)
                    self.zone_residents[z].append(c)
                    members.append(c.id)
                self.households[hid] = members
                hid += 1
                made += size
        self.n_citizens = len(self.citizens)
        self.zone_population = [len(self.zone_residents[z]) for z in range(len(cfg.ZONES))]
        # fixed jitter so each citizen keeps its place on the map
        self.map_xy = np.array([
            (cfg.ZONES[c.home_zone]["pos"][0] + rng.uniform(0.06, 0.94),
             cfg.ZONES[c.home_zone]["pos"][1] + rng.uniform(0.06, 0.94)) for c in self.citizens])

        # workplaces (adults) and school classes (children)
        workers_by_zone: dict[int, list[Citizen]] = defaultdict(list)
        pupils_by_zone: dict[int, list[Citizen]] = defaultdict(list)
        for c in self.citizens:
            if c.age_group in (1, 2) and rng.random() < cfg.EMPLOYMENT_RATE:
                weights = [cfg.ZONES[w]["work"] * (2.0 if w == c.home_zone else 1.0)
                           / (1 + _dist(c.home_zone, w)) for w in range(len(cfg.ZONES))]
                c.work_type = L.WORK
                c.work_zone = rng.choices(range(len(cfg.ZONES)), weights=weights)[0]
                workers_by_zone[c.work_zone].append(c)
            elif c.age_group == 0 and rng.random() < SCHOOL_ATTENDANCE:
                c.work_type = L.SCHOOL
                c.work_zone = c.home_zone
                pupils_by_zone[c.home_zone].append(c)
        self.groups: dict[str, dict[int, list[int]]] = {L.WORK: {}, L.SCHOOL: {}}
        for kind, by_zone, size in ((L.WORK, workers_by_zone, WORKPLACE_SIZE),
                                    (L.SCHOOL, pupils_by_zone, CLASS_SIZE)):
            for z, people in by_zone.items():
                rng.shuffle(people)
                for i in range(0, len(people), size):
                    gid = len(self.groups[kind])
                    self.groups[kind][gid] = [p.id for p in people[i:i + size]]
                    for p in people[i:i + size]:
                        p.work_id = gid

    def _build_health_system(self) -> None:
        """Create the health agents in the numbers the user chose. Capacities are
        given in real-world units and converted to the agent scale."""
        s, ag = self.settings, self.settings.to_agents
        n = {k: max(lo, min(cfg.LIMITS[k], v)) for k, v, lo in (
            ("phi", s.n_phi, 1), ("ambulances", s.n_ambulances, 1), ("hospitals", s.n_hospitals, 1),
            ("labs", s.n_labs, 1), ("care_centres", s.n_care_centres, 0),
            ("quarantine_centres", s.n_quarantine_centres, 0))}
        # per-agent workloads at this scale
        self.phi_cases_per_day = ag(cfg.PHI_TEAM_CASES_PER_DAY)
        self.ambulance_trips_per_day = ag(cfg.AMBULANCE_UNIT_TRIPS_PER_DAY)
        self.vaccine_doses_per_week = ag(s.vaccine_doses_per_week)

        self.labs, self.phis, self.hospitals, self.iccs, self.qcs, self.ambulances = [], [], [], [], [], []
        self.health_agents, self.facility_by_name, self.joined = [], {}, {}
        self.directory = {k: [] for k in ("lab", "moh", "phi", "hospital", "icc", "qc", "ambulance",
                                          "vaccination", "surveillance", "coordinator")}
        for _ in range(n["labs"]):
            self._add_agent("lab")
        self.moh = self._register(MOHOffice("MOH-Colombo", self))
        for _ in range(n["phi"]):
            self._add_agent("phi")
        for _ in range(n["hospitals"]):
            self._add_agent("hospital")
        for _ in range(n["care_centres"]):
            self._add_agent("icc")
        for _ in range(n["quarantine_centres"]):
            self._add_agent("qc")
        for _ in range(n["ambulances"]):
            self._add_agent("ambulance")
        self.vaccination = self._register(VaccinationAgent("Vaccination-Programme", self))
        self.surveillance = self._register(SurveillanceAgent("Surveillance-Epi", self))
        self.coordinator = self._register(RegionalCoordinator("Coordinator-RDHS", self))
        for a in self.citizens:
            self.bus.register(a)

    def _register(self, agent):
        """Make a new health agent known: message bus, directory facilitator, roster."""
        self.bus.register(agent)
        self.health_agents.append(agent)
        self.directory[agent.agent_type].append(agent.name)
        self.joined[agent.name] = self.day if hasattr(self, "day") else 0
        if agent.agent_type in ("hospital", "icc", "qc"):
            self.facility_by_name[agent.name] = agent
        return agent

    def _add_agent(self, kind: str):
        """Create one more agent of a kind (at start-up or during the run). Returns
        None when the area has no site left for it (config.LIMITS)."""
        s, ag = self.settings, self.settings.to_agents
        if kind == "lab":
            if len(self.labs) >= len(cfg.LAB_SITES):
                return None
            name, zone = cfg.LAB_SITES[len(self.labs)]
            a = TestingLab(f"Lab-{name}", self, zone, ag(s.pcr_tests_per_lab),
                           ag(s.pcr_tests_per_lab * cfg.RAT_SHARE_OF_PCR))
            self.labs.append(a)
        elif kind == "phi":
            if len(self.phis) >= cfg.LIMITS["phi"]:
                return None
            a = PublicHealthInspector(f"PHI-{len(self.phis) + 1}", self, [])
            self.phis.append(a)
            zone_ids = list(range(len(cfg.ZONES)))
            for i, phi in enumerate(self.phis):              # share the areas out again
                phi.zones = zone_ids[i::len(self.phis)]
            self.zone_to_phi = {z: phi.name for phi in self.phis for z in phi.zones}
        elif kind == "hospital":
            if len(self.hospitals) >= len(cfg.HOSPITAL_SITES):
                return None
            name, zone = cfg.HOSPITAL_SITES[len(self.hospitals)]
            a = Hospital(f"Hospital-{name}", self, zone, ag(s.ward_beds_per_hospital), ag(s.icu_beds_per_hospital))
            self.hospitals.append(a)
        elif kind == "icc":
            if len(self.iccs) >= len(cfg.CARE_CENTRE_SITES):
                return None
            name, zone = cfg.CARE_CENTRE_SITES[len(self.iccs)]
            a = CareCentre(f"ICC-{name}", self, zone, ag(s.beds_per_care_centre))
            self.iccs.append(a)
        elif kind == "qc":
            if len(self.qcs) >= len(cfg.QUARANTINE_SITES):
                return None
            name, zone = cfg.QUARANTINE_SITES[len(self.qcs)]
            a = QuarantineCentre(f"QC-{name}", self, zone, ag(s.beds_per_quarantine_centre))
            self.qcs.append(a)
        elif kind == "ambulance":
            if len(self.ambulances) >= cfg.LIMITS["ambulances"]:
                return None
            i = len(self.ambulances)
            a = Ambulance(f"Ambulance-{i + 1}", self, cfg.AMBULANCE_BASES[i % len(cfg.AMBULANCE_BASES)])
            a.trips_left = self.ambulance_trips_per_day
            self.ambulances.append(a)
        else:
            raise ValueError(kind)
        return self._register(a)

    def _apply_interventions(self) -> None:
        """Changes the user made for today ('step in'). New agents simply join the
        existing protocols: a new hospital starts bidding in Contract Net, a new
        PHI team takes over some areas, and so on."""
        for day, key in self.settings.interventions:
            if day != self.day:
                continue
            label = cfg.INTERVENTIONS.get(key, key)
            if key == "doses":
                self.vaccine_doses_per_week *= 2
                self.intervention_log.append({"day": day, "key": key, "agent": self.vaccination.name,
                                              "text": f"{label}: now {self.vaccine_doses_per_week * self.settings.people_per_agent:,} a week"})
                continue
            agent = self._add_agent(key)
            if agent is None:
                self.intervention_log.append({"day": day, "key": key, "agent": None,
                                              "text": f"{label}: not possible, the area has no site left"})
            else:
                self.intervention_log.append({"day": day, "key": key, "agent": agent.name,
                                              "text": f"{label}: {agent.name} joins"})

    def _seed_infection(self) -> None:
        pool = [c for c in self.zone_residents[self.settings.seed_zone] if c.age_group in (1, 2)]
        for c in self.random.sample(pool, min(self.settings.seed_cases, len(pool))):
            c.infect(0, -1)
            c.timer = 1
        self.active = {c.id for c in self.citizens if c.state != H.SUSCEPTIBLE}

    # --------------------------------------------------------------- helpers
    def phi_for_zone(self, zone: int) -> str:
        return self.zone_to_phi[zone]

    def pick_lab(self) -> str:
        """Directory facilitator: the lab with the shortest queue."""
        return min(self.labs, key=lambda lab: len(lab.queue)).name

    def pick_centre(self, centres: list) -> str | None:
        """Directory facilitator: the care/quarantine centre with most free beds, if any has space."""
        free = [c for c in centres if len(c.residents) < c.capacity]
        return max(free, key=lambda c: c.capacity - len(c.residents)).name if free else None

    def available_ambulance(self) -> str | None:
        best = max(self.ambulances, key=lambda a: a.trips_left)
        return best.name if best.trips_left > 0 else None

    def known_contacts(self, cid: int) -> list[int]:
        c = self.citizens[cid]
        contacts = [m for m in self.households[c.household] if m != cid]
        if c.work_type is not None:
            group = [m for m in self.groups[c.work_type][c.work_id] if m != cid]
            contacts += self.random.sample(group, min(6, len(group)))
        return contacts

    def release_from_facility(self, c: Citizen) -> None:
        if c.facility is None:
            return
        fac = self.facility_by_name.get(c.facility)
        if isinstance(fac, Hospital):
            fac.release_bed(c.id)
        elif isinstance(fac, CareCentre):
            fac.residents.pop(c.id, None)
        c.facility = None

    def record_cnp(self, manager: str, task: dict, proposals: list, refusals: int) -> None:
        if len(self.cnp_records) < 500:
            self.cnp_records.append({
                "day": self.day, "manager": manager, "patient": f"Citizen-{task['citizen']}",
                "need": task["need"], "bids": ", ".join(f"{s}: {sc:.2f}" for sc, s, _ in proposals),
                "refusals": refusals, "winner": proposals[0][1],
            })

    # ------------------------------------------------------------- transmission
    def _transmission(self) -> None:
        rng = self.random
        policy = self.blackboard.read("policy")
        effects = POLICY_EFFECTS[PolicyLevel(policy["level"])]
        comp = self.settings.compliance
        if policy["level"] == PolicyLevel.LOCKDOWN:
            comp = max(comp, CURFEW_ENFORCED_COMPLIANCE)   # curfews are enforced by police
        mult = {k: (0.0 if v == 0 else 1 - comp * (1 - v)) for k, v in effects.items()}
        isolated = set(policy.get("isolated_zones", []))
        beta = cfg.BASE_TRANSMISSION * self.variant.transmissibility

        citizens = self.citizens
        out = [c.goes_out() for c in citizens]
        at_work = [False] * self.n_citizens
        commuters: dict[int, list[int]] = defaultdict(list)
        markets: dict[int, list[int]] = defaultdict(list)
        for c in citizens:
            if not out[c.id]:
                continue
            if c.work_type == L.SCHOOL and mult[L.SCHOOL] > 0:
                at_work[c.id] = True
            elif c.work_type == L.WORK:
                crosses = c.work_zone != c.home_zone
                if not (crosses and (c.home_zone in isolated or c.work_zone in isolated)):
                    at_work[c.id] = True
                    if crosses:
                        commuters[c.home_zone].append(c.id)
            if c.age_group > 0 and rng.random() < MARKET_VISIT_PROB * mult[L.MARKET]:
                pettah = cfg.PETTAH_MARKET_ZONE
                if (rng.random() < PETTAH_MARKET_PROB and c.home_zone not in isolated
                        and pettah not in isolated):
                    markets[pettah].append(c.id)
                else:
                    markets[c.home_zone].append(c.id)
        market_of = {cid: m for m, ids in markets.items() for cid in ids}

        new: dict[int, tuple[int, str]] = {}

        def try_infect(src: Citizen, dst_id: int, place: str, inf: float) -> None:
            dst = citizens[dst_id]
            if dst.state != H.SUSCEPTIBLE or dst_id in new:
                return
            p = beta * inf * cfg.LOCATION_RISK[place]
            if dst.vaccinated:
                p *= 1 - cfg.VACCINE_INFECTION_PROTECTION
            if rng.random() < p:
                new[dst_id] = (src.id, place)

        for cid in list(self.active):
            src = citizens[cid]
            inf = src.infectiousness()
            if inf == 0 or src.in_facility:
                continue
            # home
            home = [m for m in self.households[src.household] if m != cid and not citizens[m].in_facility]
            if home:
                k_home = cfg.CONTACTS[L.HOME] * mult[L.HOME]
                if src.placement == Placement.HOME_ISOLATION and src.compliant:
                    k_home *= 0.5
                for _ in range(poisson(rng, k_home)):
                    try_infect(src, home[rng.randrange(len(home))], L.HOME, inf)
            if not out[cid]:
                continue
            # work / school
            if at_work[cid]:
                group = self.groups[src.work_type][src.work_id]
                present = [m for m in group if m != cid and at_work[m]]
                if present:
                    for _ in range(poisson(rng, cfg.CONTACTS[src.work_type] * mult[src.work_type])):
                        try_infect(src, present[rng.randrange(len(present))], src.work_type, inf)
                if src.work_type == L.WORK and src.work_zone != src.home_zone:
                    pool = commuters[src.home_zone]
                    if len(pool) > 1:
                        for _ in range(poisson(rng, cfg.CONTACTS[L.TRANSPORT] * mult[L.TRANSPORT])):
                            try_infect(src, pool[rng.randrange(len(pool))], L.TRANSPORT, inf)
            # market
            m = market_of.get(cid)
            if m is not None and len(markets[m]) > 1:
                pool = markets[m]
                for _ in range(poisson(rng, cfg.CONTACTS[L.MARKET])):
                    try_infect(src, pool[rng.randrange(len(pool))], L.MARKET, inf)

        for dst_id, (src_id, place) in new.items():
            citizens[dst_id].infect(self.day, src_id)
            self.active.add(dst_id)
            self.infections_by_location[place] += 1
        self.stats["new_infections_today"] = len(new)

    # ------------------------------------------------------------- daily cycle
    def step(self) -> None:
        """One simulated day. Agent types are activated in a fixed order through
        Mesa AgentSets, and the Message agent delivers messages between phases."""
        self.bus.day = self.day
        self._apply_interventions()
        for k in list(self.stats):
            if k.endswith("_today"):
                self.stats[k] = 0
        for c in self.citizens:
            if c.placement in (Placement.HOME_ISOLATION, Placement.HOME_QUARANTINE):
                c.end_home_placement_if_due()

        # 1. environment: people mix and the virus spreads
        self._transmission()

        # 2. disease progresses; symptomatic citizens request tests
        # Every infected citizen is in self.active (infections only start in _transmission and
        # _seed_infection), so the sick are found there instead of checking all citizens. Sorting
        # by id keeps the citizens' creation order, so the random draws come in the same order.
        sick = [c for c in map(self.citizens.__getitem__, sorted(self.active))
                if H.EXPOSED <= c.state <= H.CRITICAL]
        for c in sick:
            c.progress()
        self.active = {c.id for c in sick if H.EXPOSED <= c.state <= H.CRITICAL}
        self.bus.dispatch()

        # 3. facilities discharge / move patients, ambulances get ready
        for agent_type in (Hospital, CareCentre, QuarantineCentre, Ambulance):
            self._activate(agent_type)
        self.bus.dispatch()

        # 4. severe patients at home call an ambulance (Contract Net for a bed)
        for c in [c for c in sick if c.state in (H.SEVERE, H.CRITICAL) and not c.in_hospital]:
            c.seek_care()
            self.bus.dispatch()

        # 5. lab -> MOH -> PHIs -> surveillance -> coordinator (vaccine negotiation runs inside)
        for agent_type in (TestingLab, MOHOffice, PublicHealthInspector, SurveillanceAgent, RegionalCoordinator):
            self._activate(agent_type)
            self.bus.dispatch()

        self._collect()
        self.day += 1

    def _activate(self, agent_type) -> None:
        """Run `step` on every agent of a type (Mesa AgentSet); a type may have no agents."""
        agents = self.agents_by_type.get(agent_type)
        if agents:
            agents.do("step")

    def run(self, progress_callback=None) -> "SimulationResult":
        for d in range(self.settings.days):
            self.step()
            if progress_callback:
                progress_callback(d + 1, self.settings.days)
        return self.result()

    # ------------------------------------------------------------- data
    def _collect(self) -> None:
        cs = self.citizens
        states = np.array([c.state for c in cs], dtype=np.int8)
        places = np.array([c.placement for c in cs], dtype=np.int8)
        vaccinated = sum([c.vaccinated_day >= 0 for c in cs])
        self.state_snapshots.append(states)
        self.placement_snapshots.append(places)
        counts = np.bincount(states, minlength=9)
        pcounts = np.bincount(places, minlength=7)

        zones = np.array([c.home_zone for c in self.citizens]) if not hasattr(self, "_zones") else self._zones
        self._zones = zones
        active_mask = (states >= H.EXPOSED) & (states <= H.CRITICAL)
        self.zone_history.append(np.bincount(zones[active_mask], minlength=len(cfg.ZONES)).tolist())

        policy = self.blackboard.read("policy")
        situation = self.blackboard.read("situation", {})
        severe_or_critical = (states == H.SEVERE) | (states == H.CRITICAL)
        in_hosp = (places == Placement.HOSPITAL_WARD) | (places == Placement.HOSPITAL_ICU)
        row = {
            "day": self.day,
            **{H(i).name.lower(): int(counts[i]) for i in range(9)},
            "new_infections": int(self.stats["new_infections_today"]),
            "confirmed": int(self.stats["confirmed_today"]),
            "cumulative_confirmed": self.moh.cumulative_confirmed,
            "tests": int(self.stats["tests_today"]),
            "deaths_today": int(self.stats["deaths_today"]),
            "ward_used": sum(len(h.ward) for h in self.hospitals),
            "icu_used": sum(len(h.icu) for h in self.hospitals),
            "ward_capacity": sum(h.ward_capacity for h in self.hospitals),
            "icu_capacity": sum(h.icu_capacity for h in self.hospitals),
            "untreated_severe": int((severe_or_critical & ~in_hosp).sum()),
            "turned_away": int(self.stats["turned_away_today"]),
            "home_isolation": int(pcounts[Placement.HOME_ISOLATION]),
            "home_quarantine": int(pcounts[Placement.HOME_QUARANTINE]),
            "quarantine_centre": int(pcounts[Placement.QUARANTINE_CENTRE]),
            "care_centre": int(pcounts[Placement.CARE_CENTRE]),
            "vaccinated": vaccinated,
            "policy_level": int(policy["level"]),
            "policy": policy["label"],
            "isolated_zones": ", ".join(cfg.ZONES[z]["name"] for z in policy.get("isolated_zones", [])),
            "weekly_growth": situation.get("weekly_growth", 1.0),
            "messages_total": sum(self.bus.counts.values()),
        }
        for h in self.hospitals:
            row[f"ward:{h.name}"] = len(h.ward)
            row[f"icu:{h.name}"] = len(h.icu)
        self.current = row
        if self.datacollector is None:   # Mesa DataCollector: one model reporter per metric
            self.datacollector = mesa.DataCollector(
                model_reporters={key: (lambda m, key=key: m.current[key]) for key in row})
        self.datacollector.collect(self)

    def result(self) -> "SimulationResult":
        ts = self.datacollector.get_model_vars_dataframe().reset_index(drop=True)
        zones = pd.DataFrame(self.zone_history, columns=[z["name"] for z in cfg.ZONES])
        zones.insert(0, "day", ts["day"])
        last = ts.iloc[-1]
        summary = {
            "Total infections": int(self.n_citizens - last["susceptible"]),
            "Attack rate": (self.n_citizens - last["susceptible"]) / self.n_citizens,
            "Peak active infections": int(ts[["exposed", "presymptomatic", "asymptomatic", "mild",
                                               "severe", "critical"]].sum(axis=1).max()),
            "Deaths": int(last["dead"]),
            "Deaths outside hospital": int(self.stats["deaths_outside_hospital"]),
            "Confirmed cases": int(last["cumulative_confirmed"]),
            "Days with hospitals full": int(((ts["ward_used"] >= ts["ward_capacity"])
                                             | (ts["icu_used"] >= ts["icu_capacity"])).sum()),
            "Patient-days without a bed": int(self.stats["untreated_days"]),
            "Contacts traced": int(self.stats["contacts_traced"]),
            "Contract Net rounds": int(self.stats["cnp_started"]),
            "ICU transfers": int(self.stats["icu_transfers"]),
            "Vaccinated": int(last["vaccinated"]),
            "Messages exchanged": int(last["messages_total"]),
        }
        return SimulationResult(
            settings=self.settings,
            timeseries=ts,
            zones=zones,
            summary=summary,
            states=np.stack(self.state_snapshots),
            placements=np.stack(self.placement_snapshots),
            map_xy=self.map_xy,
            home_zone=self._zones,
            messages=pd.DataFrame(self.bus.log),
            message_counts=dict(self.bus.counts),
            decisions=pd.DataFrame(self.coordinator.decisions, columns=["day", "decision", "reason"]),
            cnp=pd.DataFrame(self.cnp_records),
            negotiations=pd.DataFrame(self.vaccination.negotiations),
            infections_by_location=dict(self.infections_by_location),
            scale=self.settings.people_per_agent,
            facilities=[{"name": a.name, "type": a.agent_type, "zone": a.zone, "joined": self.joined[a.name]}
                        for a in self.hospitals + self.iccs + self.qcs + self.labs],
            agents=[{"name": a.name, "type": a.agent_type, "joined": self.joined[a.name], "zone": _home_area(a)}
                    for a in self.health_agents],
            interventions=list(self.intervention_log),
        )


def _home_area(agent) -> int | None:
    """Where a health agent is drawn on the map: its site, its base, or the first area it covers."""
    if hasattr(agent, "zone"):
        return agent.zone
    if hasattr(agent, "base_zone"):
        return agent.base_zone
    zones = getattr(agent, "zones", None)
    return zones[0] if zones else None


def _dist(a: int, b: int) -> int:
    (ax, ay), (bx, by) = cfg.ZONES[a]["pos"], cfg.ZONES[b]["pos"]
    return abs(ax - bx) + abs(ay - by)


@dataclass
class SimulationResult:
    settings: cfg.SimulationSettings
    timeseries: pd.DataFrame
    zones: pd.DataFrame
    summary: dict
    states: np.ndarray
    placements: np.ndarray
    map_xy: np.ndarray
    home_zone: np.ndarray
    messages: pd.DataFrame
    message_counts: dict
    decisions: pd.DataFrame
    cnp: pd.DataFrame
    negotiations: pd.DataFrame
    infections_by_location: dict
    scale: int
    facilities: list
    agents: list
    interventions: list = field(default_factory=list)


def run_simulation(settings: cfg.SimulationSettings | None = None, progress_callback=None) -> SimulationResult:
    return OutbreakModel(settings or cfg.SimulationSettings()).run(progress_callback)
