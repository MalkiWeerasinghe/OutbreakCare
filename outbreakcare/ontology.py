"""Shared ontology: the common vocabulary every OutbreakCare agent understands.

Each agent may also keep a private ("personal") ontology, e.g. a hospital's
internal bed register, but all messages use the concepts defined here.
"""

from enum import IntEnum

ONTOLOGY_NAME = "outbreakcare-covid19"


class HealthState(IntEnum):
    SUSCEPTIBLE = 0
    EXPOSED = 1          # infected, not yet infectious
    PRESYMPTOMATIC = 2   # infectious, no symptoms yet
    ASYMPTOMATIC = 3     # infectious, never develops symptoms
    MILD = 4             # symptomatic
    SEVERE = 5           # needs a hospital ward bed
    CRITICAL = 6         # needs an ICU bed
    RECOVERED = 7
    DEAD = 8


INFECTIOUS_STATES = {
    HealthState.PRESYMPTOMATIC,
    HealthState.ASYMPTOMATIC,
    HealthState.MILD,
    HealthState.SEVERE,
    HealthState.CRITICAL,
}
ACTIVE_STATES = INFECTIOUS_STATES | {HealthState.EXPOSED}

STATE_LABELS = {
    HealthState.SUSCEPTIBLE: "Susceptible",
    HealthState.EXPOSED: "Exposed",
    HealthState.PRESYMPTOMATIC: "Presymptomatic",
    HealthState.ASYMPTOMATIC: "Asymptomatic",
    HealthState.MILD: "Mild",
    HealthState.SEVERE: "Severe",
    HealthState.CRITICAL: "Critical",
    HealthState.RECOVERED: "Recovered",
    HealthState.DEAD: "Dead",
}


class Placement(IntEnum):
    """Where a citizen is being kept, if anywhere."""
    COMMUNITY = 0
    HOME_ISOLATION = 1     # confirmed case isolating at home
    HOME_QUARANTINE = 2    # traced contact quarantining at home
    QUARANTINE_CENTRE = 3
    CARE_CENTRE = 4        # intermediate care centre
    HOSPITAL_WARD = 5
    HOSPITAL_ICU = 6


class LocationType:
    HOME = "home"
    WORK = "work"
    SCHOOL = "school"
    MARKET = "market"
    TRANSPORT = "transport"


class PolicyLevel(IntEnum):
    NORMAL = 0
    MASKS_DISTANCING = 1
    RESTRICTIONS = 2     # schools closed, work from home, market limits
    LOCKDOWN = 3         # curfew


POLICY_LABELS = {
    PolicyLevel.NORMAL: "Normal",
    PolicyLevel.MASKS_DISTANCING: "Masks & distancing",
    PolicyLevel.RESTRICTIONS: "Schools closed / WFH",
    PolicyLevel.LOCKDOWN: "Curfew / lockdown",
}

# Contact multipliers per location type under each policy (before compliance)
POLICY_EFFECTS = {
    PolicyLevel.NORMAL:           {"home": 1.0, "work": 1.0, "school": 1.0, "market": 1.0, "transport": 1.0},
    PolicyLevel.MASKS_DISTANCING: {"home": 1.0, "work": 0.7, "school": 0.7, "market": 0.7, "transport": 0.6},
    PolicyLevel.RESTRICTIONS:     {"home": 1.1, "work": 0.45, "school": 0.0, "market": 0.5, "transport": 0.4},
    PolicyLevel.LOCKDOWN:         {"home": 1.25, "work": 0.15, "school": 0.0, "market": 0.2, "transport": 0.1},
}


class Protocol:
    """Interaction protocols used in conversations."""
    REQUEST = "fipa-request"
    CONTRACT_NET = "fipa-contract-net"
    NEGOTIATION = "constraint-relaxation-negotiation"
    INFORM = "fipa-inform"


class BedType:
    WARD = "ward"
    ICU = "icu"
    CARE = "care"
