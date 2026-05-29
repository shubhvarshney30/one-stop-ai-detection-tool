#!/usr/bin/env python3
"""
train_video_probe.py — One-command video probe training for hackathon.

Assumes:
  - data/ai/ and data/real/ are populated with videos
  - scripts/train_clip_probe/ exists with training scripts

Usage:
    cd scripts/train_clip_probe
    python ../../train_video_probe.py --data-root ../../data
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).parent / "scripts" / "train_clip_probe"

def run(cmd: list[str], cwd: Path) -> int:
    print(f"\n{'='*60}")
    print(f"Running: {' '.join(cmd)}")
    print(f"{'='*60}\n")
    return subprocess.run(cmd, cwd=cwd).returncode

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=Path, default=Path("data"), help="Dataset root (ai/ and real/ subdirs)")
    parser.add_argument("--mode", choices=["browser", "native"], default="browser", help="Frame sampling mode")
    parser.add_argument("--augment", action="store_true", default=True, help="Augment frames")
    parser.add_argument("--no-augment", dest="augment", action="store_false")
    parser.add_argument("--workers", type=int, default=4, help="Embedding workers")
    args = parser.parse_args()
    
    if not (args.data_root / "ai").exists():
        print(f"ERROR: {args.data_root}/ai/ does not exist. Run hackathon_download.py first.")
        sys.exit(1)
    
    # Step 1: Embed
    cmd = [
        sys.executable, "embed_dataset.py",
        "--data-root", str(args.data_root),
        "--mode", args.mode,
        "--resume",
    ]
    if args.augment:
        cmd.append("--augment")
    
    if run(cmd, SCRIPTS) != 0:
        print("ERROR: Embedding failed")
        sys.exit(1)
    
    cache = SCRIPTS / "cache" / f"train_embs_{args.mode}.pkl"
    if not cache.exists():
        cache = SCRIPTS / "cache" / "train_embs_browser.pkl"
    
    # Step 2: Train
    model = SCRIPTS / "cache" / f"clip_probe_{args.mode}.joblib"
    if run([
        sys.executable, "train_probe.py",
        "--cache", str(cache),
        "--out", str(model),
    ], SCRIPTS) != 0:
        print("ERROR: Training failed")
        sys.exit(1)
    
    # Step 3: Calibrate
    if run([
        sys.executable, "calibrate_threshold.py",
        "--cache", str(cache),
        "--model", str(model),
    ], SCRIPTS) != 0:
        print("WARNING: Calibration had issues, using defaults")
    
    # Step 4: Export
    probe_json = args.data_root.parent / "models" / "clip_video_probe.json"
    probe_json.parent.mkdir(parents=True, exist_ok=True)
    
    thresholds = SCRIPTS / "cache" / "video_thresholds.json"
    cmd = [
        sys.executable, "export_probe.py",
        "--model", str(model),
        "--out", str(probe_json),
    ]
    if thresholds.exists():
        cmd.extend(["--thresholds-file", str(thresholds)])
    
    if run(cmd, SCRIPTS) != 0:
        print("ERROR: Export failed")
        sys.exit(1)
    
    print(f"\n{'='*60}")
    print("TRAINING COMPLETE")
    print(f"{'='*60}")
    print(f"Probe exported to: {probe_json}")
    print(f"\nRestart SlopBlock to load new probe:")
    print(f"  npm start")
    print(f"{'='*60}")

if __name__ == "__main__":
    main()
