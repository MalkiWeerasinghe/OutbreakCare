"""Surveillance, Vaccination and the BDI Regional Health Coordinator."""

from __future__ import annotations

from .. import config as cfg
from ..messaging import ACLMessage, Performative
from ..ontology import POLICY_LABELS, HealthState as H, PolicyLevel, Protocol
from .base import Agent


class SurveillanceAgent(Agent):
    """Epidemiology unit (model-based): turns raw reports into a situation
    picture (trend, growth, hotspots, bed pressure) and posts it on the
    blackboard."""

    agent_type = "surveillance"

    def __init__(self, name, model):
        super().__init__(name, model)
        self.daily_confirmed: list[int] = []
        self.zone_history: list[list[int]] = []

    def step(self) -> None:
        bb = self.model.blackboard
        by_zone = bb.read("confirmed_by_zone_today", [0] * len(cfg.ZONES))
        self.zone_history.append(by_zone)
        self.daily_confirmed.append(sum(by_zone))

        last7 = sum(self.daily_confirmed[-7:])
        prev7 = sum(self.daily_confirmed[-14:-7])
        avg7 = last7 / min(7, len(self.daily_confirmed))
        growth = (last7 / prev7) if prev7 > 0 else (2.0 if last7 > 2 else 1.0)
        rate = avg7 / self.model.n_citizens * 100_000          # cases per 100k per day

        zone_rates = []
        for z in range(len(cfg.ZONES)):
            z7 = sum(day[z] for day in self.zone_history[-7:]) / 7
            zone_rates.append(z7 / self.model.zone_population[z] * 100_000)
        min_cases = max(2, round(250 / self.model.settings.people_per_agent))  # ~250 real cases in a week
        hotspots = [z for z, r in enumerate(zone_rates)
                    if r >= max(2 * rate, 30) and sum(day[z] for day in self.zone_history[-7:]) >= min_cases]

        ward = icu = ward_cap = icu_cap = 0
        for h in self.model.directory["hospital"]:
            b = bb.read(f"beds:{h}", {})
            ward += b.get("ward", 0); ward_cap += b.get("ward_capacity", 1)
            icu += b.get("icu", 0); icu_cap += b.get("icu_capacity", 1)

        situation = {
            "day": self.day,
            "cases_7day_avg": round(avg7, 2),
            "rate_per_100k": round(rate, 1),
            "weekly_growth": round(growth, 2),
            "hotspots": hotspots,
            "zone_rates": [round(r, 1) for r in zone_rates],
            "ward_occupancy": round(ward / max(1, ward_cap), 2),
            "icu_occupancy": round(icu / max(1, icu_cap), 2),
        }
        bb.post("situation", situation, self.name, self.day)
        self.model.stats["growth"] = growth
        if self.day % 7 == 0 or hotspots or situation["icu_occupancy"] >= 0.9:
            self.send(Performative.INFORM, self.model.directory["coordinator"][0],
                      {"type": "situation", **{k: v for k, v in situation.items() if k != "zone_rates"}},
                      Protocol.INFORM)


class VaccinationAgent(Agent):
    """Holds the weekly vaccine supply and agrees an allocation per zone with
    the MOH through negotiation (constraint relaxation); then vaccinates by
    priority group (60+ first)."""

    agent_type = "vaccination"

    def __init__(self, name, model):
        super().__init__(name, model)
        self.administered = 0
        self.negotiations: list[dict] = []

    def _population_allocation(self, doses: int) -> dict[int, float]:
        n = self.model.n_citizens
        return {z: doses * self.model.zone_population[z] / n for z in range(len(cfg.ZONES))}

    def on_request(self, msg: ACLMessage) -> None:
        if msg.content.get("action") != "allocate-doses":
            return
        doses = self.model.vaccine_doses_per_week
        alloc = _round_allocation(self._population_allocation(doses), doses)
        self.negotiations.append({"day": self.day, "round": 1, "allocation": dict(alloc), "event": "proposed (by population)"})
        self.reply(msg, Performative.PROPOSE, {"allocation": alloc, "round": 1})

    def on_reject_proposal(self, msg: ACLMessage) -> None:
        """MOH wants more for hotspots: move the offer halfway towards its demand."""
        doses = self.model.vaccine_doses_per_week
        hot = set(msg.content["hotspots"])
        desired = msg.content["desired_share"]
        rnd = msg.content["round"] + 1
        base = self._population_allocation(doses)
        current_hot = sum(base[z] for z in hot) / doses
        offer_share = current_hot + (desired - current_hot) * (0.5 if rnd == 2 else 1.0)
        hot_pop = sum(self.model.zone_population[z] for z in hot)
        cold_pop = self.model.n_citizens - hot_pop
        alloc = {}
        for z in range(len(cfg.ZONES)):
            pop = self.model.zone_population[z]
            if z in hot:
                alloc[z] = doses * offer_share * pop / hot_pop
            else:
                alloc[z] = doses * (1 - offer_share) * pop / max(1, cold_pop)
        alloc = _round_allocation(alloc, doses)
        self.negotiations.append({"day": self.day, "round": rnd, "allocation": dict(alloc),
                                  "event": f"counter-offer, hotspot share {offer_share:.0%}"})
        self.send(Performative.PROPOSE, msg.sender, {"allocation": alloc, "round": rnd},
                  Protocol.NEGOTIATION, msg.conversation_id)

    def on_accept_proposal(self, msg: ACLMessage) -> None:
        alloc = {int(k): v for k, v in msg.content["allocation"].items()}
        given = sum(self._vaccinate_zone(z, n) for z, n in alloc.items())
        self.administered += given
        self.negotiations.append({"day": self.day, "round": 0, "allocation": alloc, "event": f"agreed, {given} vaccinated"})
        self.reply(msg, Performative.INFORM, {"type": "vaccination-done", "doses": given})

    def _vaccinate_zone(self, zone: int, doses: int) -> int:
        if doses <= 0:
            return 0
        candidates = [c for c in self.model.zone_residents[zone]
                      if c.alive and c.vaccinated_day < 0 and c.age_group > 0 and not c.in_hospital
                      and c.state not in (H.MILD, H.SEVERE, H.CRITICAL)]
        candidates.sort(key=lambda c: (-c.age_group, c.id))
        for c in candidates[:doses]:
            c.vaccinated_day = self.day
        return min(doses, len(candidates))


def _round_allocation(alloc: dict[int, float], total: int) -> dict[int, int]:
    floors = {z: int(v) for z, v in alloc.items()}
    remainder = total - sum(floors.values())
    order = sorted(alloc, key=lambda z: alloc[z] - floors[z], reverse=True)
    for z in order[:remainder]:
        floors[z] += 1
    return floors


class RegionalCoordinator(Agent):
    """Regional Health Coordinator (RDHS) — a BDI agent.

    Beliefs:     the latest situation (trend, growth, hotspots, bed occupancy).
    Desires:     protect lives (keep hospitals below capacity) while keeping
                 economic and social disruption as low as possible.
    Intentions:  the policy it is committed to (area-wide level + isolated
                 zones), kept for at least COMMITMENT_DAYS before relaxing.
    """

    agent_type = "coordinator"
    COMMITMENT_DAYS = 14
    # thresholds on confirmed cases per 100k per day
    T_MASKS, T_RESTRICT, T_LOCKDOWN = 8.0, 30.0, 70.0

    DESIRES = [
        "Protect lives: keep ward and ICU occupancy below capacity",
        "Stop transmission: bring weekly growth below 1.0",
        "Minimise disruption: use the mildest policy that works",
    ]

    def __init__(self, name, model):
        super().__init__(name, model)
        self.beliefs: dict = {}
        self.intention = {"level": PolicyLevel.NORMAL, "since": 0, "isolated_zones": {}}
        self.decisions: list[dict] = []

    def on_inform(self, msg: ACLMessage) -> None:
        if msg.content.get("type") == "situation":
            self.beliefs.update(msg.content)              # belief revision

    def step(self) -> None:
        if not self.model.settings.coordinated:
            return
        # always perceive the blackboard as well as messages
        self.beliefs.update(self.model.blackboard.read("situation", {}))
        if not self.beliefs:
            return
        changed = self._deliberate_level() | self._deliberate_zones()
        if changed:
            self._act()

    # -- deliberation: generate options and filter by desires/commitment ----
    def _deliberate_level(self) -> bool:
        b = self.beliefs
        rate, growth = b.get("rate_per_100k", 0), b.get("weekly_growth", 1)
        pressure = max(b.get("ward_occupancy", 0), b.get("icu_occupancy", 0))

        desired = PolicyLevel.NORMAL
        reasons = []
        if rate >= self.T_MASKS or (growth > 1.4 and rate >= self.T_MASKS / 2):
            desired, reasons = PolicyLevel.MASKS_DISTANCING, [f"{rate:.0f} cases/100k/day, growth x{growth:.2f}"]
        if rate >= self.T_RESTRICT or pressure >= 0.75:
            desired, reasons = PolicyLevel.RESTRICTIONS, [f"{rate:.0f} cases/100k/day, beds {pressure:.0%} full"]
        if rate >= self.T_LOCKDOWN or pressure >= 0.95:
            desired, reasons = PolicyLevel.LOCKDOWN, [f"{rate:.0f} cases/100k/day, beds {pressure:.0%} full"]

        current = self.intention["level"]
        committed_for = self.day - self.intention["since"]
        if desired > current:                                   # escalate at once
            new = desired
        elif desired < current and committed_for >= self.COMMITMENT_DAYS and growth < 1.0:
            new = PolicyLevel(current - 1)                     # relax one step at a time
            reasons = [f"falling trend (growth x{growth:.2f}) after {committed_for} days"]
        else:
            return False
        self.decisions.append({"day": self.day, "decision": f"{POLICY_LABELS[current]} -> {POLICY_LABELS[new]}",
                               "reason": "; ".join(reasons)})
        self.intention["level"], self.intention["since"] = new, self.day
        return True

    def _deliberate_zones(self) -> bool:
        changed = False
        isolated = self.intention["isolated_zones"]
        hotspots = self.beliefs.get("hotspots", [])
        zone_rates = self.model.blackboard.read("situation", {}).get("zone_rates", [])
        for z in hotspots:
            if z not in isolated and self.intention["level"] < PolicyLevel.LOCKDOWN:
                isolated[z] = self.day
                self.decisions.append({"day": self.day, "decision": f"Isolate {cfg.ZONES[z]['name']}",
                                       "reason": f"hotspot: {zone_rates[z]:.0f} cases/100k/day"})
                changed = True
        for z, since in list(isolated.items()):
            if self.day - since >= self.COMMITMENT_DAYS and z not in hotspots:
                del isolated[z]
                self.decisions.append({"day": self.day, "decision": f"Lift isolation of {cfg.ZONES[z]['name']}",
                                       "reason": "no longer a hotspot"})
                changed = True
        return changed

    # -- means-end: carry out the intention -----------------------------------
    def _act(self) -> None:
        level = int(self.intention["level"])
        zones = sorted(self.intention["isolated_zones"])
        policy = {"level": level, "label": POLICY_LABELS[PolicyLevel(level)], "isolated_zones": zones}
        self.model.blackboard.post("policy", policy, self.name, self.day)
        for moh in self.model.directory["moh"]:
            self.send(Performative.INFORM, moh, {"type": "policy", **policy}, Protocol.INFORM)
