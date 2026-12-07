"""Run OutbreakCare from the command line and compare coordinated vs uncoordinated response.

Usage:  python run_simulation.py [--variant "Delta (2021)"] [--days 150] [--seed 42]
"""

import argparse
import time

from outbreakcare import SimulationSettings, run_simulation
from outbreakcare.config import AREA_NAME, SCALE, VARIANTS


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--variant", default="Delta (2021)", choices=list(VARIANTS))
    p.add_argument("--days", type=int, default=150)
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()

    print(f"OutbreakCare - {AREA_NAME} - COVID-19 {args.variant} - {args.days} days")
    print(f"(1 agent = {SCALE} residents)\n")
    results = {}
    for coordinated in (False, True):
        label = "Coordinated MAS" if coordinated else "No coordination"
        t = time.time()
        s = SimulationSettings(variant=args.variant, days=args.days, random_seed=args.seed,
                               coordinated=coordinated)
        results[label] = run_simulation(s)
        print(f"  ran '{label}' in {time.time() - t:.1f}s")

    print(f"\n{'Metric':32s}" + "".join(f"{k:>18s}" for k in results))
    for metric in next(iter(results.values())).summary:
        row = f"{metric:32s}"
        for r in results.values():
            v = r.summary[metric]
            row += f"{v:>18.1%}" if isinstance(v, float) else f"{v:>18,}"
        print(row)

    coord = results["Coordinated MAS"]
    if not coord.decisions.empty:
        print("\nCoordinator (BDI) decisions:")
        for _, d in coord.decisions.iterrows():
            print(f"  day {d.day:3d}: {d.decision:45s} ({d.reason})")


if __name__ == "__main__":
    main()
