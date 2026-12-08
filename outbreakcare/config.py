"""Simulation configuration for OutbreakCare.

All epidemiological values are approximate figures taken from the COVID-19
literature and are meant for teaching/simulation only. Zone populations are
illustrative approximations, not census figures.
"""

from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Study area: Colombo Divisional Secretariat (DS) Division, Colombo District
# ---------------------------------------------------------------------------
AREA_NAME = "Colombo DS Division (Colombo District)"

# 1 simulated citizen agent represents SCALE real residents (1-in-50 sample).
SCALE = 50

# Schematic 3x3 map. Populations are illustrative (approx.).
# work_attraction: how strongly the zone pulls in workers (offices, port, markets)
ZONES = [
    # name,                       postcode, population, (x, y), work_attraction
    {"name": "Fort",               "code": "Colombo 01", "population": 12000, "pos": (0, 0), "work": 5.0},
    {"name": "Slave Island",       "code": "Colombo 02", "population": 25000, "pos": (1, 0), "work": 1.5},
    {"name": "Maradana",           "code": "Colombo 10", "population": 45000, "pos": (2, 0), "work": 2.0},
    {"name": "Pettah",             "code": "Colombo 11", "population": 20000, "pos": (0, 1), "work": 4.0},
    {"name": "Hulftsdorp",         "code": "Colombo 12", "population": 30000, "pos": (1, 1), "work": 1.5},
    {"name": "Dematagoda",         "code": "Colombo 09", "population": 50000, "pos": (2, 1), "work": 1.0},
    {"name": "Kotahena",           "code": "Colombo 13", "population": 55000, "pos": (0, 2), "work": 1.0},
    {"name": "Mattakkuliya",       "code": "Colombo 15", "population": 70000, "pos": (1, 2), "work": 1.5},
    {"name": "Grandpass",          "code": "Colombo 14", "population": 50000, "pos": (2, 2), "work": 1.0},
]

PETTAH_MARKET_ZONE = 3  # index of Pettah: hosts the large central market

# Age groups: 0-17, 18-39, 40-59, 60+ (approx. Sri Lankan age structure)
AGE_GROUPS = ["0-17", "18-39", "40-59", "60+"]
AGE_DISTRIBUTION = [0.27, 0.32, 0.26, 0.15]
EMPLOYMENT_RATE = 0.60          # share of 18-59 year olds with a workplace
HOUSEHOLD_SIZE_MEAN = 4

# ---------------------------------------------------------------------------
# COVID-19 disease model (approximate literature values)
# ---------------------------------------------------------------------------
# Durations in days: (mean, sd)
LATENT_PERIOD = (3.0, 1.0)            # Exposed, not yet infectious
PRESYMPTOMATIC_PERIOD = (2.0, 0.7)    # infectious before symptoms (incubation ~5 d)
ASYMPTOMATIC_PERIOD = (8.0, 2.0)
MILD_PERIOD = (7.0, 2.0)
TIME_TO_SEVERE = (4.0, 1.5)           # mild -> severe
SEVERE_PERIOD = (9.0, 2.5)            # hospital ward stay
TIME_TO_CRITICAL = (3.0, 1.0)         # severe -> critical
CRITICAL_PERIOD = (12.0, 3.0)         # ICU stay

ASYMPTOMATIC_INFECTIOUSNESS = 0.45    # relative to symptomatic
PRESYMPTOMATIC_INFECTIOUSNESS = 1.0

# Per age group
P_SYMPTOMATIC = [0.30, 0.60, 0.70, 0.80]
P_SEVERE_GIVEN_SYMPTOMS = [0.005, 0.025, 0.07, 0.20]
P_CRITICAL_GIVEN_SEVERE = [0.10, 0.15, 0.25, 0.35]
P_DEATH_IN_ICU = [0.05, 0.15, 0.30, 0.50]
P_DEATH_CRITICAL_NO_ICU = 0.90
SEVERE_UNTREATED_CRITICAL_MULTIPLIER = 1.6   # severe patient without a bed


@dataclass(frozen=True)
class Variant:
    name: str
    transmissibility: float   # multiplier on base transmission
    severity: float           # multiplier on P(severe)
    note: str


VARIANTS = {
    "Original (2020)": Variant("Original (2020)", 1.0, 1.0, "R0 approx. 2.5-3"),
    "Delta (2021)": Variant("Delta (2021)", 2.4, 1.4, "R0 approx. 5-6, more severe"),
    "Omicron (2022)": Variant("Omicron (2022)", 3.4, 0.45, "very transmissible, milder"),
}

# Base probability of transmission per contact (see README "Calibration").
BASE_TRANSMISSION = 0.085

# Contacts per day an infectious person makes at each location type
CONTACTS = {"home": 3, "work": 4, "school": 6, "market": 6, "transport": 4}

# Relative risk per contact by location. Household contacts repeat every day, so
# the per-day risk is lower; this gives a household secondary attack rate of
# roughly 25-40%, in line with COVID-19 household studies.
LOCATION_RISK = {"home": 0.35, "work": 1.0, "school": 1.0, "market": 0.8, "transport": 1.2}

# Vaccination (simplified "fully vaccinated" status)
VACCINE_INFECTION_PROTECTION = 0.55
VACCINE_SEVERE_PROTECTION = 0.85

# ---------------------------------------------------------------------------
# Health system. Facilities are fictional. The user chooses how many of each
# there are (SimulationSettings); sites are taken from these lists in order.
# ---------------------------------------------------------------------------
HOSPITAL_SITES = [("Central", 2), ("Harbour", 7), ("Kotahena", 6), ("Fort", 0)]       # (name, zone)
LAB_SITES = [("City", 5), ("Port", 7), ("Central", 1)]
CARE_CENTRE_SITES = [("Fort", 0), ("Kotahena", 6), ("Grandpass", 8)]
QUARANTINE_SITES = [("Hulftsdorp", 4), ("SlaveIsland", 1), ("Dematagoda", 5)]
AMBULANCE_BASES = [2, 7, 0, 6, 4, 8, 1, 5]                                           # zones

LIMITS = {"phi": 9, "ambulances": 8, "hospitals": len(HOSPITAL_SITES), "labs": len(LAB_SITES),
          "care_centres": len(CARE_CENTRE_SITES), "quarantine_centres": len(QUARANTINE_SITES)}

# Workload one agent can handle, in real-world units. Each PHI or ambulance agent
# stands for a team / fleet, so it scales with the population sample.
PHI_TEAM_CASES_PER_DAY = 250        # cases a PHI team can investigate per day
AMBULANCE_UNIT_TRIPS_PER_DAY = 300  # patient trips an ambulance unit can make per day
RAT_SHARE_OF_PCR = 0.8              # rapid antigen tests per lab = 80% of its PCR capacity

# Changes a user can make while the outbreak is running ("step in"): key -> label
INTERVENTIONS = {
    "hospital": "Open a new hospital",
    "phi": "Add a PHI team",
    "ambulance": "Add an ambulance unit",
    "lab": "Open a testing lab",
    "icc": "Open a care centre",
    "qc": "Open a quarantine centre",
    "doses": "Double the weekly vaccine doses",
}

CONTACT_TRACING_SUCCESS = 0.70  # chance a known contact is found
QUARANTINE_DAYS = 14
ISOLATION_DAYS = 10


@dataclass
class SimulationSettings:
    """User-adjustable settings (exposed in the dashboard).

    Health-system capacities are in real-world units; the model converts them
    to the agent scale (1 agent = `people_per_agent` residents).
    """
    variant: str = "Delta (2021)"
    days: int = 150
    seed_cases: int = 8
    seed_zone: int = PETTAH_MARKET_ZONE
    compliance: float = 0.75          # share of people following rules
    test_seeking: float = 0.60        # share of symptomatic people who get tested
    coordinated: bool = True          # False = agents act without coordination
    vaccination: bool = True
    vaccination_start_day: int = 60
    random_seed: int = 42

    # population detail
    people_per_agent: int = SCALE     # 25, 50 or 100 residents per citizen agent

    # health system resources (real-world units)
    n_phi: int = 3                    # PHI teams
    n_ambulances: int = 3             # ambulance units
    n_hospitals: int = 2
    ward_beds_per_hospital: int = 750
    icu_beds_per_hospital: int = 150
    n_labs: int = 1
    pcr_tests_per_lab: int = 2500     # per day
    n_care_centres: int = 1
    beds_per_care_centre: int = 1250
    n_quarantine_centres: int = 1
    beds_per_quarantine_centre: int = 2000
    vaccine_doses_per_week: int = 6000
    # changes made during the run: ((day, intervention key), ...), applied at the start of that day
    interventions: tuple = ()
    extra: dict = field(default_factory=dict)

    def to_agents(self, real: float) -> int:
        """Convert a real-world quantity to agent units (at least 1 if real > 0)."""
        return 0 if real <= 0 else max(1, round(real / self.people_per_agent))
