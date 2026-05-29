#!/usr/bin/env python3
"""
pipeline.py — Master pipeline: download → dedup → stats → frame extraction.
One command to prepare the entire training dataset.

Usage:
    # Full pipeline (requires HF_TOKEN, PEXELS_API_KEY, PIXABAY_API_KEY env vars)
    python pipeline.py --all
    
    # Just download and dedup (skip API sources)
    python pipeline.py --datasets deepaction synthvid shareveo3 kling --dedup
    
    # Resume after partial failure
    python pipeline.py --all --resume
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent


def run(cmd: list[str], cwd: Path = None) -> int:
    """Run a command and stream output."""
    print(f"\n{'='*60}")
    print(f"Running: {' '.join(cmd)}")
    print(f"{'='*60}\n")
    result = subprocess.run(cmd, cwd=cwd or SCRIPTS_DIR)
    return result.returncode


def main():
    parser = argparse.ArgumentParser(description="Master dataset preparation pipeline")
    parser.add_argument("--all", action="store_true", help="Run complete pipeline")
    parser.add_argument("--datasets", nargs="+", choices=["deepaction", "synthvid", "shareveo3", "kling", "pexels", "pixabay"], help="Specific datasets")
    parser.add_argument("--skip-download", action="store_true", help="Skip download phase")
    parser.add_argument("--skip-dedup", action="store_true", help="Skip deduplication")
    parser.add_argument("--skip-stats", action="store_true", help="Skip statistics")
    parser.add_argument("--skip-frames", action="store_true", help="Skip frame extraction")
    parser.add_argument("--resume", action="store_true", help="Resume from previous state")
    parser.add_argument("--workers", type=int, default=4, help="Frame extraction workers")
    args = parser.parse_args()
    
    # Check environment
    hf_token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN")
    pexels_key = os.environ.get("PEXELS_API_KEY")
    pixabay_key = os.environ.get("PIXABAY_API_KEY")
    
    if not hf_token:
        print("WARNING: No HF_TOKEN set. HuggingFace downloads may fail for gated datasets.")
        print("Set with: export HF_TOKEN=hf_...")
    
    data_root = Path("data")
    ai_dir = data_root / "ai"
    real_dir = data_root / "real"
    
    # ── Phase 1: Download ───────────────────────────────────────────
    if not args.skip_download and (args.all or args.datasets):
        download_cmd = [sys.executable, "download_datasets.py"]
        
        if args.all:
            download_cmd.append("--all")
        elif args.datasets:
            for ds in args.datasets:
                download_cmd.extend(["--dataset", ds])
        
        if pexels_key:
            download_cmd.extend(["--pexels-key", pexels_key])
        if pixabay_key:
            download_cmd.extend(["--pixabay-key", pixabay_key])
        
        download_cmd.append("--stats")
        
        if run(download_cmd) != 0:
            print("ERROR: Download phase failed")
            if not args.resume:
                sys.exit(1)
    
    # ── Phase 2: Deduplication ──────────────────────────────────────
    if not args.skip_dedup and (args.all or args.datasets):
        dedup_cmd = [sys.executable, "download_datasets.py", "--dedup", "--stats"]
        if run(dedup_cmd) != 0:
            print("WARNING: Deduplication had issues")
    
    # ── Phase 3: Statistics ─────────────────────────────────────────
    if not args.skip_stats:
        stats_cmd = [sys.executable, "dataset_stats.py", "--input", str(data_root), "--format", "markdown", "--output", "DATASET_REPORT.md"]
        run(stats_cmd)
        
        # Also JSON for programmatic access
        json_cmd = [sys.executable, "dataset_stats.py", "--input", str(data_root), "--format", "json", "--output", "cache/dataset_stats.json"]
        run(json_cmd)
    
    # ── Phase 4: Frame Extraction ───────────────────────────────────
    if not args.skip_frames:
        # Extract from AI videos
        if ai_dir.exists() and any(ai_dir.iterdir()):
            frame_cmd = [
                sys.executable, "extract_frames.py",
                "--input", str(ai_dir),
                "--output", "cache/frames/ai",
                "--recursive",
                "--workers", str(args.workers),
                "--json-summary", "cache/frame_extraction_ai.json",
            ]
            run(frame_cmd)
        
        # Extract from real videos
        if real_dir.exists() and any(real_dir.iterdir()):
            frame_cmd = [
                sys.executable, "extract_frames.py",
                "--input", str(real_dir),
                "--output", "cache/frames/real",
                "--recursive",
                "--workers", str(args.workers),
                "--json-summary", "cache/frame_extraction_real.json",
            ]
            run(frame_cmd)
    
    print(f"\n{'='*60}")
    print("PIPELINE COMPLETE")
    print(f"{'='*60}")
    print(f"Dataset location: {data_root.absolute()}")
    print(f"Report: DATASET_REPORT.md")
    print(f"\nNext steps:")
    print(f"  1. Review DATASET_REPORT.md")
    print(f"  2. cd scripts/train_clip_probe")
    print(f"  3. python embed_dataset.py --data-root ../../data/train --mode browser --augment")
    print(f"  4. python train_probe.py --cache cache/train_embs_browser.pkl")
    print(f"  5. python calibrate_threshold.py")
    print(f"  6. python export_probe.py --out ../../models/clip_video_probe.json")


if __name__ == "__main__":
    main()
