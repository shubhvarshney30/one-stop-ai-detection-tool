#!/usr/bin/env python3
"""
hackathon_download.py — Minimal viable dataset downloader for Slop Scan hackathon.

Downloads ONLY from HuggingFace datasets that contain actual video files.
No APIs. No Pexels. No Pixabay. No orchestration. Just videos.

Usage:
    python hackathon_download.py --all    # Download everything (~4 hours)
    python hackathon_download.py --deepaction  # Download DeepAction v1 only (~2 hours)

Expected output:
    data/
    ├── ai/
    │   ├── animate_diff/     (from BDAnimateDiffLightning)
    │   ├── cogvideo/         (from CogVideoX5B)
    │   ├── runway/           (from RunwayML)
    │   ├── stable_video_diffusion/ (from StableDiffusion)
    │   ├── veo/              (from Veo)
    │   └── videopoet/        (from VideoPoet)
    └── real/
        └── pexels/           (from Pexels folder in DeepAction)
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

import requests
from tqdm import tqdm

# ── Config ─────────────────────────────────────────────────────────
DATA_ROOT = Path("data")
AI_DIR = DATA_ROOT / "ai"
REAL_DIR = DATA_ROOT / "real"
CACHE_DIR = Path("cache")

VIDEO_EXTS = {".mp4", ".webm", ".mov", ".avi", ".mkv"}
CHUNK_SIZE = 8192

# Folder name → label mapping for DeepAction v1
DEEPACTION_LABELS = {
    "BDAnimateDiffLightning": "animate_diff",
    "CogVideoX5B": "cogvideo",
    "RunwayML": "runway",
    "StableDiffusion": "stable_video_diffusion",
    "Veo": "veo",
    "VideoPoet": "videopoet",
    "Pexels": "real",
}

# Archive datasets: repo_id → (archive_pattern, label, max_extract)
ARCHIVE_DATASETS = {
    "ductai199x/synth-vid-detect": {
        "pattern": "test/fake/{label}/*.tar.gz",
        "labels": ["sora", "luma", "pika", "cogvid"],
        "max_per_label": 50,
        "target_dir": AI_DIR,
    },
    "WenhaoWang/ShareVeo3": {
        "pattern": "generated_videos_veo3_tar/*.tar",
        "label": "veo",
        "max_extract": 100,
        "target_dir": AI_DIR / "veo",  # merges with DeepAction's veo
    },
    "nyuuzyou/klingai": {
        "pattern": "resource_*.zip",
        "label": "kling",
        "max_extract": 100,
        "target_dir": AI_DIR / "kling",
    },
}

# ── Utils ──────────────────────────────────────────────────────────
def ensure_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p

def file_hash(path: Path) -> str:
    """Quick dedup hash."""
    h = hashlib.blake2b(digest_size=8)
    h.update(str(path.stat().st_size).encode())
    with open(path, "rb") as f:
        h.update(f.read(4096))
    return h.hexdigest()

def is_video(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTS

def download_hf_file(repo_id: str, filename: str, dest: Path) -> bool:
    """Download a single file from HuggingFace."""
    url = f"https://huggingface.co/datasets/{repo_id}/resolve/main/{filename}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    
    for attempt in range(3):
        try:
            resp = requests.get(url, stream=True, timeout=120)
            resp.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                    if chunk:
                        f.write(chunk)
            return True
        except Exception as e:
            if attempt == 2:
                print(f"  FAIL {filename}: {e}")
                return False
            time.sleep(2)
    return False

# ── DeepAction v1 (Direct video files) ───────────────────────────
def download_deepaction(limit_per_label: int = 1000) -> int:
    """Download DeepAction v1 — the crown jewel dataset with 2,600 labeled videos."""
    from huggingface_hub import list_repo_files
    
    repo_id = "faridlab/deepaction_v1"
    print(f"\n=== DeepAction v1 ===")
    print(f"Scanning {repo_id}...")
    
    try:
        files = list(list_repo_files(repo_id, repo_type="dataset"))
    except Exception as e:
        print(f"ERROR: Cannot list {repo_id}: {e}")
        return 0
    
    # Group by folder
    folder_files: Dict[str, List[str]] = {}
    for f in files:
        parts = f.split("/")
        if len(parts) < 2:
            continue
        folder = parts[0]
        if folder not in DEEPACTION_LABELS:
            continue
        if not any(f.lower().endswith(ext) for ext in VIDEO_EXTS):
            continue
        folder_files.setdefault(folder, []).append(f)
    
    total = 0
    for folder, label in DEEPACTION_LABELS.items():
        videos = folder_files.get(folder, [])
        if not videos:
            continue
        
        target = REAL_DIR / label if label == "real" else AI_DIR / label
        ensure_dir(target)
        
        # Shuffle and limit
        import random
        random.shuffle(videos)
        videos = videos[:limit_per_label]
        
        print(f"\n{folder} → {label}: {len(videos)} videos")
        
        for vf in tqdm(videos, desc=folder, leave=False):
            dest = target / Path(vf).name
            if dest.exists():
                continue
            if download_hf_file(repo_id, vf, dest):
                total += 1
    
    print(f"\nDeepAction v1: Downloaded {total} videos")
    return total

# ── Archive Extraction ───────────────────────────────────────────
def extract_archive_dataset(repo_id: str, config: Dict, temp_dir: Path) -> int:
    """Download and extract video archives from a HuggingFace dataset."""
    from huggingface_hub import list_repo_files
    
    print(f"\n=== {repo_id} ===")
    try:
        files = list(list_repo_files(repo_id, repo_type="dataset"))
    except Exception as e:
        print(f"ERROR: {e}")
        return 0
    
    total = 0
    
    if "labels" in config:
        # Multi-label archive dataset (e.g., synth-vid-detect)
        for label in config["labels"]:
            pattern = config["pattern"].format(label=label)
            # Simple glob matching
            prefix = pattern.split("*")[0]
            archives = [f for f in files if f.startswith(prefix) and (f.endswith(".tar.gz") or f.endswith(".tar"))]
            
            if not archives:
                print(f"  No archives found for {label}")
                continue
            
            target = ensure_dir(config["target_dir"] / label)
            
            for arch in tqdm(archives[:3], desc=f"{label} archives", leave=False):  # Max 3 archives
                arch_path = temp_dir / Path(arch).name
                if download_hf_file(repo_id, arch, arch_path):
                    total += _extract_videos(arch_path, target, config["max_per_label"])
    else:
        # Single-label archive dataset (e.g., ShareVeo3, Kling)
        pattern = config["pattern"]
        prefix = pattern.split("*")[0]
        archives = [f for f in files if f.startswith(prefix) and (f.endswith(".tar") or f.endswith(".zip"))]
        
        if not archives:
            print(f"  No archives found")
            return 0
        
        target = ensure_dir(config["target_dir"])
        
        for arch in tqdm(archives[:5], desc="archives", leave=False):  # Max 5 archives
            arch_path = temp_dir / Path(arch).name
            if download_hf_file(repo_id, arch, arch_path):
                total += _extract_videos(arch_path, target, config["max_extract"])
    
    print(f"  Extracted {total} videos from {repo_id}")
    return total

def _extract_videos(archive_path: Path, target_dir: Path, max_videos: int) -> int:
    """Extract videos from tar/tar.gz/zip, move to target."""
    extracted = 0
    temp_extract = archive_path.parent / f"extract_{archive_path.stem}"
    ensure_dir(temp_extract)
    
    try:
        if archive_path.suffix == ".zip" or str(archive_path).endswith(".zip"):
            with zipfile.ZipFile(archive_path, 'r') as z:
                z.extractall(temp_extract)
        else:
            with tarfile.open(archive_path, "r:*") as t:
                t.extractall(temp_extract)
        
        # Find and move videos
        videos = [f for f in temp_extract.rglob("*") if is_video(f)]
        for v in videos[:max_videos]:
            dest = target_dir / v.name
            if not dest.exists():
                shutil.move(str(v), str(dest))
                extracted += 1
        
    except Exception as e:
        print(f"  Extraction error: {e}")
    finally:
        shutil.rmtree(temp_extract, ignore_errors=True)
        archive_path.unlink(missing_ok=True)
    
    return extracted

# ── Deduplication ─────────────────────────────────────────────────
def dedup_dir(directory: Path) -> Tuple[int, int]:
    """Remove duplicate videos by hash."""
    if not directory.exists():
        return 0, 0
    
    videos = [f for f in directory.rglob("*") if is_video(f)]
    seen: Dict[str, Path] = {}
    removed = 0
    
    for v in tqdm(videos, desc="Dedup", leave=False):
        try:
            h = file_hash(v)
            if h in seen:
                # Keep larger file
                if v.stat().st_size > seen[h].stat().st_size:
                    seen[h].unlink()
                    seen[h] = v
                else:
                    v.unlink()
                removed += 1
            else:
                seen[h] = v
        except Exception:
            pass
    
    return len(seen), removed

# ── Stats ────────────────────────────────────────────────────────
def print_stats() -> None:
    print(f"\n{'='*60}")
    print("DATASET STATS")
    print(f"{'='*60}")
    
    total_ai = 0
    total_real = 0
    
    for label_dir in sorted(AI_DIR.iterdir()) if AI_DIR.exists() else []:
        if not label_dir.is_dir():
            continue
        count = len([f for f in label_dir.iterdir() if is_video(f)])
        total_ai += count
        print(f"  AI/{label_dir.name:25s}: {count:4d}")
    
    for label_dir in sorted(REAL_DIR.iterdir()) if REAL_DIR.exists() else []:
        if not label_dir.is_dir():
            continue
        count = len([f for f in label_dir.iterdir() if is_video(f)])
        total_real += count
        print(f"  REAL/{label_dir.name:24s}: {count:4d}")
    
    print(f"\n  TOTAL AI:   {total_ai}")
    print(f"  TOTAL REAL: {total_real}")
    print(f"  GRAND TOTAL: {total_ai + total_real}")
    print(f"{'='*60}")

# ── Main ───────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="Download everything")
    parser.add_argument("--deepaction", action="store_true", help="DeepAction v1 only")
    parser.add_argument("--archives", action="store_true", help="Archive datasets only")
    parser.add_argument("--limit", type=int, default=1000, help="Max per label for DeepAction")
    parser.add_argument("--dedup", action="store_true", help="Run deduplication")
    args = parser.parse_args()
    
    ensure_dir(AI_DIR)
    ensure_dir(REAL_DIR)
    ensure_dir(CACHE_DIR)
    
    total = 0
    
    if args.all or args.deepaction:
        total += download_deepaction(limit_per_label=args.limit)
    
    if args.all or args.archives:
        with tempfile.TemporaryDirectory(dir=str(CACHE_DIR)) as td:
            temp_path = Path(td)
            for repo_id, config in ARCHIVE_DATASETS.items():
                total += extract_archive_dataset(repo_id, config, temp_path)
    
    if args.dedup or args.all:
        print("\nDeduplicating...")
        ai_kept, ai_removed = dedup_dir(AI_DIR)
        real_kept, real_removed = dedup_dir(REAL_DIR)
        print(f"AI: {ai_kept} kept, {ai_removed} removed")
        print(f"Real: {real_kept} kept, {real_removed} removed")
    
    print_stats()
    
    print(f"\n{'='*60}")
    print("NEXT STEPS:")
    print(f"{'='*60}")
    print("1. cd scripts/train_clip_probe")
    print("2. python embed_dataset.py --data-root ../../data --mode browser --augment")
    print("3. python train_probe.py --cache cache/train_embs_browser.pkl")
    print("4. python export_probe.py --model cache/clip_probe_browser.joblib --out ../../models/clip_video_probe.json")
    print(f"{'='*60}")

if __name__ == "__main__":
    main()
