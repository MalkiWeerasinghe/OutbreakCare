"""Citizen agent: a resident of the study area (simple reflex agent).

Percepts: own symptoms, test results, quarantine/isolation orders, policy on
the blackboard. Actions: move between home/work/school/market, seek a test,
call an ambulance, follow (or ignore) rules.
"""

from __future__ import annotations

from .. import config as cfg
from ..messaging import ACLMessage, Performative
from ..ontology import HealthState as H, Placement, Protocol
from .base import Agent


_MILD = int(H.MILD)
_STAY_HOME = frozenset({int(H.SEVERE), int(H.CRITICAL), int(H.DEAD)})
_IN_FACILITY = int(Placement.QUARANTINE_CENTRE)     # this and above: kept in a facility


def _duration(rng, mean_sd) -> int:
    mean, sd = mean_sd
    return max(1, int(round(rng.gauss(mean, sd))))


class Citizen(Agent):
    agent_type = "citizen"

    def __init__(self, cid: int, model, age_group: int, home_zone: int, household: int):
        super().__init__(f"Citizen-{cid}", model)
        self.id = cid
        self.age_group = age_group
        self.home_zone = home_zone
        self.household = household
        self.work_type: str | None = None     # "work" / "school" / None
        self.work_id: int | None = None
        self.work_zone: int = home_zone
        self.compliant = model.random.random() < model.settings.compliance

        self.state = H.SUSCEPTIBLE
        self.timer = 0
        self.next_state: H | None = None
        self.severe_decided = False
        self.days_without_bed = 0

        self.placement = Placement.COMMUNITY
        self.placement_until = -1
        self.facility: str | None = None
        self.vaccinated_day = -1
        self.confirmed = False
        self.test_pending = False
        self.infected_day = -1
        self.infected_by = -1

    # -- properties --------------------------------------------------------
    @property
    def alive(self) -> bool:
        return self.state != H.DEAD

    @property
    def vaccinated(self) -> bool:
        """Protected 14 days after vaccination."""
        return self.vaccinated_day >= 0 and self.model.day >= self.vaccinated_day + 14

    @property
    def in_facility(self) -> bool:
        return self.placement >= Placement.QUARANTINE_CENTRE

    @property
    def in_hospital(self) -> bool:
        return self.placement in (Placement.HOSPITAL_WARD, Placement.HOSPITAL_ICU)

    def infectiousness(self) -> float:
        if self.state == H.ASYMPTOMATIC:
            return cfg.ASYMPTOMATIC_INFECTIOUSNESS
        if self.state == H.PRESYMPTOMATIC:
            return cfg.PRESYMPTOMATIC_INFECTIOUSNESS
        if self.state in (H.MILD, H.SEVERE, H.CRITICAL):
            return 1.0
        return 0.0

    def goes_out(self) -> bool:
        """Does the citizen leave home today? (Called for every citizen every day, so it
        compares plain ints: same rules as the enum names in the comments.)"""
        state, placement = self.state, self.placement
        if placement >= _IN_FACILITY or state in _STAY_HOME:
            return False            # kept in a facility, or severe, critical or dead
        if placement:               # home isolation / home quarantine
            return not self.compliant
        return not (state == _MILD and self.compliant)   # compliant mild cases stay home

    # -- disease progression -------------------------------------------------
    def infect(self, day: int, source: int) -> None:
        self.state = H.EXPOSED
        self.infected_day = day
        self.infected_by = source
        self.timer = _duration(self.model.random, cfg.LATENT_PERIOD)

    def progress(self) -> None:
        """Advance the disease by one day (natural history of COVID-19)."""
        if self.state in (H.SUSCEPTIBLE, H.RECOVERED, H.DEAD):
            return
        rng = self.model.random
        variant = self.model.variant

        if self.state == H.CRITICAL:
            if self._dies_today():
                self._die()
                return

        if self.state in (H.SEVERE, H.CRITICAL) and not self.in_hospital:
            self.days_without_bed += 1
            self.model.stats["untreated_days"] += 1

        self.timer -= 1
        if self.timer > 0:
            return

        if self.state == H.EXPOSED:
            if rng.random() < cfg.P_SYMPTOMATIC[self.age_group]:
                self._enter(H.PRESYMPTOMATIC, cfg.PRESYMPTOMATIC_PERIOD)
            else:
                self._enter(H.ASYMPTOMATIC, cfg.ASYMPTOMATIC_PERIOD)
        elif self.state == H.PRESYMPTOMATIC:
            p = cfg.P_SEVERE_GIVEN_SYMPTOMS[self.age_group] * variant.severity
            if self.vaccinated:
                p *= 1 - cfg.VACCINE_SEVERE_PROTECTION
            if rng.random() < p:
                self._enter(H.MILD, cfg.TIME_TO_SEVERE)
                self.next_state = H.SEVERE
            else:
                self._enter(H.MILD, cfg.MILD_PERIOD)
                self.next_state = H.RECOVERED
            self.on_symptoms()
        elif self.state == H.ASYMPTOMATIC:
            self._recover()
        elif self.state == H.MILD:
            if self.next_state == H.SEVERE:
                self._enter(H.SEVERE, cfg.TIME_TO_CRITICAL)
                self.severe_decided = False
            else:
                self._recover()
        elif self.state == H.SEVERE:
            if not self.severe_decided:
                self.severe_decided = True
                p = cfg.P_CRITICAL_GIVEN_SEVERE[self.age_group]
                if self.days_without_bed > 0:
                    p = min(0.95, p * cfg.SEVERE_UNTREATED_CRITICAL_MULTIPLIER)
                if rng.random() < p:
                    self._enter(H.CRITICAL, cfg.CRITICAL_PERIOD)
                else:
                    total = _duration(rng, cfg.SEVERE_PERIOD)
                    self.timer = max(1, total - cfg.TIME_TO_CRITICAL[0])
            else:
                self._recover()
        elif self.state == H.CRITICAL:
            self._recover()

    def _enter(self, state: H, duration) -> None:
        self.state = state
        self.timer = _duration(self.model.random, duration)

    def _dies_today(self) -> bool:
        if self.placement == Placement.HOSPITAL_ICU:
            p_total = cfg.P_DEATH_IN_ICU[self.age_group]
            days = cfg.CRITICAL_PERIOD[0]
        else:
            p_total = cfg.P_DEATH_CRITICAL_NO_ICU
            days = 5.0
        daily = 1 - (1 - p_total) ** (1 / days)
        return self.model.random.random() < daily

    def _die(self) -> None:
        self.state = H.DEAD
        self.model.stats["deaths_today"] += 1
        if not self.in_hospital:
            self.model.stats["deaths_outside_hospital"] += 1

    def _recover(self) -> None:
        self.state = H.RECOVERED
        self.next_state = None

    # -- health-seeking behaviour (reactive) -------------------------------
    def on_symptoms(self) -> None:
        if self.confirmed or self.test_pending:
            return
        if self.model.random.random() < self.model.settings.test_seeking:
            lab = self.model.pick_lab()
            self.test_pending = True
            self.send(Performative.REQUEST, lab, {"action": "test", "citizen": self.id,
                                                   "priority": 0, "reason": "symptoms"})

    def seek_care(self) -> None:
        """Severe/critical patient not in hospital calls an ambulance."""
        need = "icu" if self.state == H.CRITICAL else "ward"
        ambulance = self.model.available_ambulance()
        if ambulance is not None:
            self.send(Performative.REQUEST, ambulance, {"action": "transport", "citizen": self.id,
                                                         "need": need, "zone": self.home_zone},
                      Protocol.REQUEST)

    # -- messages -----------------------------------------------------------
    def on_inform(self, msg: ACLMessage) -> None:
        c = msg.content
        if c.get("type") == "test-result":
            self.test_pending = False
            if c.get("positive"):
                self.confirmed = True
                if self.placement in (Placement.COMMUNITY, Placement.HOME_QUARANTINE):
                    self.placement = Placement.HOME_ISOLATION
                    self.placement_until = self.day + cfg.ISOLATION_DAYS
        elif c.get("type") == "quarantine-order":
            if self.placement == Placement.COMMUNITY:
                self.placement = Placement.HOME_QUARANTINE
                self.placement_until = self.day + cfg.QUARANTINE_DAYS

    def on_failure(self, msg: ACLMessage) -> None:
        pass   # e.g. no bed found: stays home and tries again tomorrow

    def end_home_placement_if_due(self) -> None:
        if self.placement in (Placement.HOME_ISOLATION, Placement.HOME_QUARANTINE):
            if self.day >= self.placement_until and self.state not in (H.SEVERE, H.CRITICAL):
                self.placement = Placement.COMMUNITY
