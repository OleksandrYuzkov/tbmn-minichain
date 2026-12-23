"""Залежність часу майнінгу від складності: >= 10 запусків на кожен рівень, графік з логарифмічною віссю."""
import csv
import statistics
import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from minichain.block import BlockHeader, mine

LEVELS = [8, 12, 16, 18, 20]
RUNS = 10
OUT = Path("results")


def run():
    OUT.mkdir(exist_ok=True)
    rows = []
    for d in LEVELS:
        for r in range(RUNS):
            header = BlockHeader(1, time.time(), f"{d:02d}{r:02d}".ljust(64, "a"), "b" * 64, d)
            t0 = time.perf_counter()
            _, tries = mine(header)
            dt = time.perf_counter() - t0
            rows.append({"difficulty": d, "run": r + 1, "seconds": round(dt, 5), "tries": tries})
            print(f"складність {d:2d} біт, запуск {r + 1:2d}: {dt:8.4f} с, спроб {tries}", flush=True)
    with open(OUT / "mining.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["difficulty", "run", "seconds", "tries"])
        w.writeheader()
        w.writerows(rows)
    return rows


def plot(rows):
    stats = []
    for d in LEVELS:
        secs = [r["seconds"] for r in rows if r["difficulty"] == d]
        tries = [r["tries"] for r in rows if r["difficulty"] == d]
        stats.append((d, statistics.mean(secs), statistics.stdev(secs), min(secs), max(secs), statistics.mean(tries)))
    rate = sum(s[5] for s in stats) / sum(s[1] for s in stats)
    fig, ax = plt.subplots(figsize=(8, 5))
    xs = [s[0] for s in stats]
    for d in LEVELS:
        pts = [r["seconds"] for r in rows if r["difficulty"] == d]
        ax.scatter([d] * len(pts), pts, s=14, color="#9aa5b1", zorder=2, label="окремі запуски" if d == LEVELS[0] else None)
    ax.errorbar(xs, [s[1] for s in stats], yerr=[s[2] for s in stats], fmt="o-", color="#1660c4",
                capsize=5, lw=2, zorder=3, label="середнє ± стандартне відхилення")
    theory = [2 ** d / rate for d in xs]
    ax.plot(xs, theory, "--", color="#d64545", lw=1.5, label=f"теорія 2^d / {rate:,.0f} хеш/с".replace(",", " "))
    ax.set_yscale("log")
    ax.set_xlabel("Складність d, нульових бітів на початку хешу (4 біти = 1 hex-нуль)")
    ax.set_ylabel("Час майнінгу блоку, с (логарифмічна шкала)")
    ax.set_title("Час майнінгу від складності (10 запусків на рівень)")
    ax.set_xticks(xs)
    ax.grid(True, which="both", alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "mining.png", dpi=150)
    with open(OUT / "mining_summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["difficulty", "mean_s", "stdev_s", "min_s", "max_s", "mean_tries", "expected_tries"])
        for s in stats:
            w.writerow([s[0], f"{s[1]:.4f}", f"{s[2]:.4f}", f"{s[3]:.4f}", f"{s[4]:.4f}", f"{s[5]:.0f}", 2 ** s[0]])
    print(f"\nшвидкість хешування {rate:,.0f} хеш/с")
    for s in stats:
        print(f"d={s[0]:2d}: середнє {s[1]:.4f} с, sd {s[2]:.4f}, min {s[3]:.4f}, max {s[4]:.4f}, "
              f"спроб {s[5]:,.0f} (очікується {2 ** s[0]:,})")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--plot-only":
        with open(OUT / "mining.csv", encoding="utf-8") as f:
            data = [{"difficulty": int(r["difficulty"]), "run": int(r["run"]), "seconds": float(r["seconds"]),
                     "tries": int(r["tries"])} for r in csv.DictReader(f)]
    else:
        data = run()
    plot(data)
