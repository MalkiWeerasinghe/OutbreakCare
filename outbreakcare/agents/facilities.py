"""Resource agents (hospitals, care and quarantine centres) and ambulances."""

from __future__ import annotations

from .. import config as cfg
from ..messaging import ACLMessage, Performative
from ..ontology import HealthState as H, Placement, Protocol
from .base import Agent, ContractNetManager


def zone_distance(a: int, b: int) -> int:
    (ax, ay), (bx, by) = cfg.ZONES[a]["pos"], cfg.ZONES[b]["pos"]
    return abs(ax - bx) + abs(ay - by)


class Hospital(Agent):
    """Utility-based resource agent with ward and ICU beds.

    Contractor in Contract Net: bids for patients according to free beds and
    distance. Manager in Contract Net: looks for an ICU bed in another hospital
    when a ward patient becomes critical and its own ICU is full.
    """

    agent_type = "hospital"

    def __init__(self, name, model, zone, ward_beds, icu_beds):
        super().__init__(name, model)
        self.zone = zone
        self.ward_capacity = ward_beds
        self.icu_capacity = icu_beds
        self.ward: set[int] = set()
        self.icu: set[int] = set()
        self.cnp = ContractNetManager(self)
        self.seeking_transfer: set[int] = set()

    def free(self, need: str) -> int:
        if need == "icu":
            return self.icu_capacity - len(self.icu)
        return self.ward_capacity - len(self.ward)

    def receive(self, msg: ACLMessage) -> None:
        if self.cnp.handle(msg):
            return
        super().receive(msg)

    # -- contractor role ----------------------------------------------------
    def on_cfp(self, msg: ACLMessage) -> None:
        need = msg.content["need"]
        free = self.free(need)
        if free <= 0:
            self.reply(msg, Performative.REFUSE, {"reason": f"no free {need} bed"})
            return
        capacity = self.icu_capacity if need == "icu" else self.ward_capacity
        distance = zone_distance(self.zone, msg.content["zone"])
        score = 0.6 * (free / capacity) + 0.4 * (1 - distance / 4)
        self.reply(msg, Performative.PROPOSE, {"score": round(score, 3), "free_beds": free,
                                                "distance": distance, "need": need})

    def on_accept_proposal(self, msg: ACLMessage) -> None:
        cid, need = msg.content["citizen"], msg.content["need"]
        if self.admit(cid, need):
            self.reply(msg, Performative.INFORM, {"admitted": cid, "bed": need, "hospital": self.name})
        else:
            self.reply(msg, Performative.FAILURE, {"reason": "bed taken meanwhile"})

    def on_request(self, msg: ACLMessage) -> None:
        """Direct admission request (used when agents do not coordinate)."""
        cid, need = msg.content["citizen"], msg.content["need"]
        if self.admit(cid, need):
            self.reply(msg, Performative.AGREE, {"admitted": cid, "bed": need})
        else:
            self.reply(msg, Performative.REFUSE, {"reason": f"no free {need} bed"})

    def admit(self, cid: int, need: str) -> bool:
        c = self.model.citizens[cid]
        if not c.alive or self.free(need) <= 0:
            return False
        self.model.release_from_facility(c)
        (self.icu if need == "icu" else self.ward).add(cid)
        c.placement = Placement.HOSPITAL_ICU if need == "icu" else Placement.HOSPITAL_WARD
        c.facility = self.name
        self.model.stats["admissions_today"] += 1
        return True

    def release_bed(self, cid: int) -> None:
        self.ward.discard(cid)
        self.icu.discard(cid)
        self.seeking_transfer.discard(cid)

    # -- daily behaviour ---------------------------------------------------
    def step(self) -> None:
        moh = self.model.directory["moh"][0]
        for cid in list(self.ward | self.icu):
            c = self.model.citizens[cid]
            if c.facility != self.name:
                self.release_bed(cid)
            elif c.state == H.DEAD:
                self.release_bed(cid)
                c.facility = None
                self.send(Performative.INFORM, moh, {"type": "death", "citizen": cid, "where": self.name},
                          Protocol.INFORM)
            elif c.state == H.RECOVERED:
                self.release_bed(cid)
                c.facility = None
                c.placement = Placement.COMMUNITY
                self.send(Performative.INFORM, moh, {"type": "discharge", "citizen": cid}, Protocol.INFORM)
            elif cid in self.icu and c.state != H.CRITICAL:
                self.icu.discard(cid)               # step down to the ward
                self.ward.add(cid)
                c.placement = Placement.HOSPITAL_WARD

        # Critical patients in the ward need ICU
        for cid in list(self.ward):
            c = self.model.citizens[cid]
            if c.state != H.CRITICAL:
                continue
            if self.free("icu") > 0:
                self.ward.discard(cid)
                self.icu.add(cid)
                c.placement = Placement.HOSPITAL_ICU
            elif self.model.settings.coordinated and cid not in self.seeking_transfer:
                others = [h for h in self.model.directory["hospital"] if h != self.name]
                self.seeking_transfer.add(cid)
                self.cnp.call_for_proposals(
                    others, {"citizen": cid, "need": "icu", "zone": self.zone, "reason": "ICU transfer"},
                    on_awarded=lambda winner, content, cid=cid: self._transferred(cid),
                    on_failed=lambda task, cid=cid: self.seeking_transfer.discard(cid))

        self.model.blackboard.post(f"beds:{self.name}", {
            "ward": len(self.ward), "ward_capacity": self.ward_capacity,
            "icu": len(self.icu), "icu_capacity": self.icu_capacity}, self.name, self.day)

    def _transferred(self, cid: int) -> None:
        self.model.stats["icu_transfers"] += 1
        self.release_bed(cid)


class CareCentre(Agent):
    """Intermediate Care Centre: isolates and monitors mild confirmed cases so
    they do not infect their households, keeping hospital beds free."""

    agent_type = "icc"
    placement_type = Placement.CARE_CENTRE
    stay_days = cfg.ISOLATION_DAYS

    def __init__(self, name, model, zone, beds):
        super().__init__(name, model)
        self.zone = zone
        self.capacity = beds
        self.residents: dict[int, int] = {}   # citizen -> release day

    def on_request(self, msg: ACLMessage) -> None:
        if msg.content.get("action") != "admit":
            return
        admitted, rejected = [], []
        for cid in msg.content["citizens"]:
            c = self.model.citizens[cid]
            if len(self.residents) < self.capacity and c.alive and not c.in_hospital and cid not in self.residents:
                self.model.release_from_facility(c)
                self.residents[cid] = self.day + self.stay_days
                c.placement = self.placement_type
                c.facility = self.name
                admitted.append(cid)
            else:
                rejected.append(cid)
        perf = Performative.AGREE if admitted else Performative.REFUSE
        self.reply(msg, perf, {"admitted": admitted, "rejected": rejected,
                               "free": self.capacity - len(self.residents)})

    def step(self) -> None:
        for cid, until in list(self.residents.items()):
            c = self.model.citizens[cid]
            if c.facility != self.name:
                del self.residents[cid]             # moved to hospital
            elif not c.alive:
                del self.residents[cid]
                c.facility = None
            elif self.day >= until and c.state not in (H.MILD, H.SEVERE, H.CRITICAL):
                del self.residents[cid]
                c.facility = None
                c.placement = Placement.COMMUNITY
        self.model.blackboard.post(f"beds:{self.name}", {"used": len(self.residents),
                                                          "capacity": self.capacity}, self.name, self.day)


class QuarantineCentre(CareCentre):
    """Holds traced contacts for 14 days, away from their households."""

    agent_type = "qc"
    placement_type = Placement.QUARANTINE_CENTRE
    stay_days = cfg.QUARANTINE_DAYS


class Ambulance(Agent):
    """Request agent that moves severe patients to a hospital.

    Coordinated: runs a Contract Net among all hospitals and takes the patient
    to the best bidder. Uncoordinated: drives to the nearest hospital and the
    patient is turned away if it is full.
    """

    agent_type = "ambulance"

    def __init__(self, name, model, base_zone):
        super().__init__(name, model)
        self.base_zone = base_zone
        self.trips_left = 0          # set by the model once capacities are known
        self.cnp = ContractNetManager(self)
        self.direct: dict[str, int] = {}

    def receive(self, msg: ACLMessage) -> None:
        if self.cnp.handle(msg):
            return
        super().receive(msg)

    def step(self) -> None:
        self.trips_left = self.model.ambulance_trips_per_day

    def on_request(self, msg: ACLMessage) -> None:
        c = msg.content
        citizen = self.model.citizens[c["citizen"]]
        if citizen.in_hospital or not citizen.alive:
            return
        if self.trips_left <= 0:
            self.reply(msg, Performative.REFUSE, {"reason": "no trips left today"})
            return
        self.trips_left -= 1
        task = {"citizen": c["citizen"], "need": c["need"], "zone": c["zone"]}
        if self.model.settings.coordinated:
            self.cnp.call_for_proposals(
                self.model.directory["hospital"], task,
                on_awarded=lambda winner, content: None,
                on_failed=lambda t, requester=msg.sender: self._no_bed(requester))
        else:
            nearest = min(self.model.hospitals, key=lambda h: zone_distance(h.zone, c["zone"]))
            out = self.send(Performative.REQUEST, nearest.name, dict(task, action="admit"))
            self.direct[out.conversation_id] = c["citizen"]

    def on_agree(self, msg: ACLMessage) -> None:
        self.direct.pop(msg.conversation_id, None)

    def on_refuse(self, msg: ACLMessage) -> None:
        cid = self.direct.pop(msg.conversation_id, None)
        if cid is not None:
            self._no_bed(self.model.citizens[cid].name)

    def _no_bed(self, requester: str) -> None:
        self.model.stats["turned_away_today"] += 1
        self.send(Performative.FAILURE, requester, {"reason": "no hospital bed available"}, Protocol.REQUEST)
