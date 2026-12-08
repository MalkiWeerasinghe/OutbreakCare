"""Public health agents: Testing Lab, MOH office and Public Health Inspectors."""

from __future__ import annotations

from collections import defaultdict

from .. import config as cfg
from ..messaging import ACLMessage, Performative
from ..ontology import ACTIVE_STATES, INFECTIOUS_STATES, HealthState as H, Placement, Protocol
from .base import Agent


class TestingLab(Agent):
    """Resource agent: runs PCR (accurate, results next day) and rapid antigen
    tests (less sensitive, same day) up to a daily capacity."""

    agent_type = "lab"
    PCR_SENSITIVITY = 0.90
    RAT_SENSITIVITY = 0.65

    def __init__(self, name, model, zone, pcr_per_day, rat_per_day):
        super().__init__(name, model)
        self.zone = zone
        self.pcr_capacity = pcr_per_day
        self.rat_capacity = rat_per_day
        self.queue: list[dict] = []
        self.pcr_in_progress: list[tuple[int, bool]] = []
        self.tests_today = 0

    def on_request(self, msg: ACLMessage) -> None:
        c = msg.content
        if c.get("action") != "test":
            return
        citizens = c.get("citizens", [c.get("citizen")])
        for cid in citizens:
            self.queue.append({"citizen": cid, "priority": c.get("priority", 1), "day": self.day})
        if msg.sender.startswith("PHI"):
            self.reply(msg, Performative.AGREE, {"queued": len(citizens), "backlog": len(self.queue)})

    def step(self) -> None:
        self.tests_today = 0
        # 1. Release yesterday's PCR results
        for cid, positive in self.pcr_in_progress:
            self._report(cid, positive, "PCR")
        self.pcr_in_progress = []

        # 2. Drop stale requests, prioritise symptomatic people (priority 0)
        self.queue = [q for q in self.queue if self.day - q["day"] <= 3]
        self.queue.sort(key=lambda q: (q["priority"], q["day"]))
        pcr_batch = self.queue[: self.pcr_capacity]
        rest = self.queue[self.pcr_capacity:]
        rat_batch = [q for q in rest if q["priority"] > 0][: self.rat_capacity]
        rat_ids = {id(q) for q in rat_batch}
        self.queue = [q for q in rest if id(q) not in rat_ids]

        for q in pcr_batch:
            c = self.model.citizens[q["citizen"]]
            self.pcr_in_progress.append((c.id, self._detect(c, pcr=True)))
        for q in rat_batch:
            c = self.model.citizens[q["citizen"]]
            self._report(c.id, self._detect(c, pcr=False), "RAT")
        self.tests_today = len(pcr_batch) + len(rat_batch)
        self.model.stats["tests_today"] += self.tests_today
        self.model.blackboard.post("lab_backlog", len(self.queue), self.name, self.day)

    def _detect(self, c, pcr: bool) -> bool:
        rng = self.model.random
        if c.state in INFECTIOUS_STATES:
            return rng.random() < (self.PCR_SENSITIVITY if pcr else self.RAT_SENSITIVITY)
        if c.state == H.EXPOSED:
            return rng.random() < (0.5 if pcr else 0.1)
        return False

    def _report(self, cid: int, positive: bool, method: str) -> None:
        c = self.model.citizens[cid]
        if not c.alive:
            return
        self.send(Performative.INFORM, c.name, {"type": "test-result", "positive": positive}, Protocol.INFORM)
        if positive and not c.confirmed:
            moh = self.model.directory["moh"][0]
            self.send(Performative.INFORM, moh, {"type": "positive-case", "citizen": cid,
                                                  "zone": c.home_zone, "age_group": c.age_group,
                                                  "symptomatic": c.state in (H.MILD, H.SEVERE, H.CRITICAL),
                                                  "method": method}, Protocol.INFORM)


class MOHOffice(Agent):
    """Medical Officer of Health: local public-health manager for the area.

    Model-based + goal-based: keeps track of confirmed cases by zone, assigns
    contact tracing to PHIs, places confirmed cases in care, carries out the
    coordinator's policy and negotiates vaccine doses for hotspots.
    """

    agent_type = "moh"

    def __init__(self, name, model):
        super().__init__(name, model)
        self.new_cases: list[dict] = []
        self.confirmed_by_zone_today = [0] * len(cfg.ZONES)
        self.cumulative_confirmed = 0
        self.deaths_reported = 0
        self.negotiation_round = 0

    # -- perception -------------------------------------------------------
    def on_inform(self, msg: ACLMessage) -> None:
        c = msg.content
        t = c.get("type")
        if t == "positive-case":
            self.new_cases.append(c)
            self.confirmed_by_zone_today[c["zone"]] += 1
            self.cumulative_confirmed += 1
        elif t == "death":
            self.deaths_reported += 1
        elif t == "policy":
            for phi in self.model.directory["phi"]:
                self.send(Performative.REQUEST, phi, {"action": "enforce-policy", "level": c["level"],
                                                       "isolated_zones": c.get("isolated_zones", [])})
        elif t == "vaccination-done":
            pass

    def on_agree(self, msg: ACLMessage) -> None:
        pass   # care centre admitted some patients; the rest stay in home isolation

    def on_refuse(self, msg: ACLMessage) -> None:
        pass

    # -- negotiation with the Vaccination agent (constraint relaxation) ----
    def on_propose(self, msg: ACLMessage) -> None:
        alloc = {int(k): v for k, v in msg.content["allocation"].items()}
        rnd = msg.content.get("round", 1)
        hotspots = self.model.blackboard.read("situation", {}).get("hotspots", [])
        total = max(1, sum(alloc.values()))
        if not hotspots or rnd >= 3:
            self.reply(msg, Performative.ACCEPT_PROPOSAL, {"allocation": alloc})
            return
        pop_share = sum(self.model.zone_population[z] for z in hotspots) / self.model.n_citizens
        relax = {1: 2.5, 2: 1.8}.get(rnd, 1.0)            # demand relaxes each round
        desired = min(0.8, pop_share * relax)
        actual = sum(alloc.get(z, 0) for z in hotspots) / total
        if actual >= desired - 1e-9:
            self.reply(msg, Performative.ACCEPT_PROPOSAL, {"allocation": alloc})
        else:
            self.reply(msg, Performative.REJECT_PROPOSAL, {"hotspots": hotspots,
                                                           "desired_share": round(desired, 3),
                                                           "round": rnd})

    # -- daily behaviour ---------------------------------------------------
    def step(self) -> None:
        coordinated = self.model.settings.coordinated
        self.model.blackboard.post("confirmed_by_zone_today", list(self.confirmed_by_zone_today),
                                   self.name, self.day)
        self.model.stats["confirmed_today"] = sum(self.confirmed_by_zone_today)

        if coordinated and self.new_cases:
            # 1. Contact tracing: assign each case to the PHI covering its zone
            by_phi = defaultdict(list)
            for case in self.new_cases:
                by_phi[self.model.phi_for_zone(case["zone"])].append(case["citizen"])
            for phi, cases in by_phi.items():
                self.send(Performative.REQUEST, phi, {"action": "trace-contacts", "cases": cases})

            # 2. Move mild, higher-risk confirmed cases to the intermediate care centre
            candidates = [case["citizen"] for case in self.new_cases
                          if case["age_group"] >= 2 or case["symptomatic"]]
            icc = self.model.pick_centre(self.model.iccs)
            if candidates and icc is not None:
                self.send(Performative.REQUEST, icc, {"action": "admit", "citizens": candidates})

        # 3. Weekly vaccine request (opens a negotiation)
        s = self.model.settings
        if s.vaccination and self.day >= s.vaccination_start_day and (self.day - s.vaccination_start_day) % 7 == 0:
            hotspots = self.model.blackboard.read("situation", {}).get("hotspots", []) if coordinated else []
            self.send(Performative.REQUEST, self.model.directory["vaccination"][0],
                      {"action": "allocate-doses", "hotspots": hotspots}, Protocol.NEGOTIATION)

        self.new_cases = []
        self.confirmed_by_zone_today = [0] * len(cfg.ZONES)


class PublicHealthInspector(Agent):
    """PHI: traces contacts of confirmed cases and places them in quarantine.

    Goal-based agent with limited daily capacity; asks the Quarantine Centre
    for beds (REQUEST) and falls back to home quarantine when it refuses.
    """

    agent_type = "phi"

    def __init__(self, name, model, zones):
        super().__init__(name, model)
        self.zones = zones
        self.case_queue: list[int] = []
        self.policy_level = 0

    def on_request(self, msg: ACLMessage) -> None:
        c = msg.content
        if c.get("action") == "trace-contacts":
            self.case_queue.extend(c["cases"])
            self.reply(msg, Performative.AGREE, {"queued": len(c["cases"]), "backlog": len(self.case_queue)})
        elif c.get("action") == "enforce-policy":
            self.policy_level = c["level"]
            self.reply(msg, Performative.AGREE, {"level": c["level"]})

    def on_agree(self, msg: ACLMessage) -> None:
        self._home_quarantine(msg.content.get("rejected", []))

    def on_refuse(self, msg: ACLMessage) -> None:
        self._home_quarantine(msg.content.get("rejected", []))

    def _home_quarantine(self, citizens: list[int]) -> None:
        for cid in citizens:
            c = self.model.citizens[cid]
            self.send(Performative.INFORM, c.name, {"type": "quarantine-order"}, Protocol.INFORM)

    def step(self) -> None:
        capacity = self.model.phi_cases_per_day
        todo, self.case_queue = self.case_queue[:capacity], self.case_queue[capacity:]
        if not todo:
            return
        rng = self.model.random
        found: set[int] = set()
        for cid in todo:
            for contact in self.model.known_contacts(cid):
                if rng.random() < cfg.CONTACT_TRACING_SUCCESS:
                    found.add(contact)
        found = [f for f in found if self._can_quarantine(self.model.citizens[f])]
        self.model.stats["contacts_traced"] += len(found)
        if not found:
            return
        qc = self.model.pick_centre(self.model.qcs)
        if qc is not None:
            self.send(Performative.REQUEST, qc, {"action": "admit", "citizens": found})
        else:
            self._home_quarantine(found)        # no quarantine centre with space
        self.send(Performative.REQUEST, self.model.pick_lab(),
                  {"action": "test", "citizens": found, "priority": 1})

    @staticmethod
    def _can_quarantine(c) -> bool:
        return (c.alive and not c.confirmed and c.placement == Placement.COMMUNITY
                and c.state != H.RECOVERED)
