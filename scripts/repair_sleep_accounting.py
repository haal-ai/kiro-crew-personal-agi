"""Preview by default. Use --apply only after stopping and backing up the app."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.store import Store
from backend.maintenance import Maintenance
from backend.sleep_accounting import collect_power_events,repair_sleep_accounting


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',required=True,help='Exact app-owned account directory containing hub.sqlite3')
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    root=Path(args.data_dir).expanduser().resolve()
    if not (root/'hub.sqlite3').is_file():parser.error('Existing app database required; no database will be created')
    store=Store(root)
    if args.apply and Maintenance(store).state()['active']:
        parser.error('Confirm active AI work has stopped before applying an accounting repair')
    print(json.dumps(repair_sleep_accounting(store,collect_power_events(),apply=args.apply),indent=2))


if __name__=='__main__':main()
