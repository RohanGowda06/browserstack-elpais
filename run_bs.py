# run_bs.py
import json
import subprocess
import os
from multiprocessing.pool import ThreadPool

with open("browserstack.json") as f:
    caps = json.load(f).get("capabilities", [])

def run_index(i):
    env = os.environ.copy()
    env["RUN_ON_BS"] = "true"
    env["BS_CAP_INDEX"] = str(i)
    cmd = ["python", "scraper.py"]
    p = subprocess.run(cmd, env=env)
    return p.returncode

if __name__ == "__main__":
    n = min(len(caps), 5)
    pool = ThreadPool(n)
    results = pool.map(run_index, list(range(n)))
    pool.close()
    pool.join()
    codes = set(results)
    print("Return codes:", codes)
    exit(max(results) if results else 0)
