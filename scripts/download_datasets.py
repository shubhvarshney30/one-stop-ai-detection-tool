#!/usr/bin/env python3
"""
download_datasets.py — Hackathon MVP dataset downloader.
Downloads AI video datasets from HuggingFace and real videos from Pexels/Pixabay.

Usage:
    python download_datasets.py --all
    python download_datasets.py --dataset deepaction --limit 1000
    python download_datasets.py --dataset pexels --limit 500
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

import requests
from tqdm import tqdm

# ── Configuration ──────────────────────────────────────────────────
DATA_ROOT = Path("data")
AI_DIR = DATA_ROOT / "ai"
REAL_DIR = DATA_ROOT / "real"
CACHE_DIR = Path("cache")
METADATA_FILE = CACHE_DIR / "download_metadata.json"

MAX_RETRIES = 3
RETRY_DELAY = 2.0
CHUNK_SIZE = 8192
MAX_WORKERS = 8

# Dataset configurations
DATASET_CONFIGS = {
    "deepaction": {
        "repo_id": "faridlab/deepaction_v1",
        "subset": None,
        "split": "train",
        "label_map": "auto",  # Will inspect dataset structure
        "target_limit": 1000,
        "category": "mixed",  # Has both real and AI
    },
    "synthvid": {
        "repo_id": "ductai199x/synth-vid-detect",
        "subset": None,
        "split": "train",
        "label_map": "auto",
        "target_limit": 1000,
        "category": "mixed",
    },
    "shareveo3": {
        "repo_id": "WenhaoWang/ShareVeo3",
        "subset": None,
        "split": "train",
        "label_map": {"ai": "veo"},
        "target_limit": 300,
        "category": "ai",
    },
    "kling": {
        "repo_id": "nyuuzyou/klingai",
        "subset": None,
        "split": "train",
        "label_map": {"ai": "kling"},
        "target_limit": 300,
        "category": "ai",
    },
}

VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".avi", ".mkv", ".m4v", ".3gp"}

# ── Logging ────────────────────────────────────────────────────────
def log(msg: str, level: str = "INFO") -> None:
    timestamp = time.strftime("%H:%M:%S")
    print(f"[{timestamp}] [{level}] {msg}", flush=True)

# ── Resume / Metadata ────────────────────────────────────────────
class DownloadTracker:
    def __init__(self, cache_path: Path = METADATA_FILE):
        self.cache_path = cache_path
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.data: Dict = self._load()

    def _load(self) -> Dict:
        if self.cache_path.exists():
            try:
                return json.loads(self.cache_path.read_text())
            except Exception:
                pass
        return {"completed": {}, "failed": {}, "labels": {}}

    def save(self) -> None:
        self.cache_path.write_text(json.dumps(self.data, indent=2))

    def is_done(self, dataset: str, file_id: str) -> bool:
        return file_id in self.data["completed"].get(dataset, {})

    def mark_done(self, dataset: str, file_id: str, info: Dict) -> None:
        self.data.setdefault("completed", {}).setdefault(dataset, {})[file_id] = info
        self.save()

    def mark_failed(self, dataset: str, file_id: str, error: str) -> None:
        self.data.setdefault("failed", {}).setdefault(dataset, {})[file_id] = error
        self.save()

    def get_label(self, dataset: str, file_id: str) -> Optional[str]:
        return self.data.get("labels", {}).get(dataset, {}).get(file_id)

    def set_label(self, dataset: str, file_id: str, label: str) -> None:
        self.data.setdefault("labels", {}).setdefault(dataset, {})[file_id] = label
        self.save()

    def get_stats(self, dataset: str) -> Tuple[int, int]:
        completed = len(self.data.get("completed", {}).get(dataset, {}))
        failed = len(self.data.get("failed", {}).get(dataset, {}))
        return completed, failed

# ── File Operations ──────────────────────────────────────────────
def get_file_hash(path: Path) -> str:
    """Quick hash for deduplication (first 8KB + last 8KB + size)."""
    h = hashlib.blake2b(digest_size=16)
    size = path.stat().st_size
    h.update(str(size).encode())
    with open(path, "rb") as f:
        h.update(f.read(8192))
        if size > 16384:
            f.seek(-8192, 2)
            h.update(f.read(8192))
    return h.hexdigest()

def is_video_file(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTENSIONS

def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path

def safe_remove(path: Path) -> None:
    try:
        if path.is_file():
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path)
    except Exception:
        pass

# ── Download Core ──────────────────────────────────────────────────
def download_file(url: str, dest: Path, timeout: int = 120) -> bool:
    """Download with retries and resume support."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    
    headers = {}
    temp_path = dest.with_suffix(dest.suffix + ".tmp")
    
    # Resume partial download
    if temp_path.exists():
        partial_size = temp_path.stat().st_size
        headers["Range"] = f"bytes={partial_size}-"
    
    for attempt in range(MAX_RETRIES):
        try:
            resp = requests.get(url, headers=headers, timeout=timeout, stream=True)
            if resp.status_code == 416:  # Range not satisfiable, start fresh
                headers.pop("Range", None)
                temp_path.unlink(missing_ok=True)
                resp = requests.get(url, headers=headers, timeout=timeout, stream=True)
            
            resp.raise_for_status()
            
            mode = "ab" if headers.get("Range") else "wb"
            with open(temp_path, mode) as f:
                for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                    if chunk:
                        f.write(chunk)
            
            shutil.move(str(temp_path), str(dest))
            return True
            
        except Exception as e:
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY * (attempt + 1))
            else:
                log(f"Failed to download {url}: {e}", "ERROR")
                temp_path.unlink(missing_ok=True)
                return False
    
    return False

def download_with_progress(urls: List[Tuple[str, Path]], desc: str, max_workers: int = MAX_WORKERS) -> List[Path]:
    """Download multiple files with progress bar."""
    downloaded: List[Path] = []
    failed: List[str] = []
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_url = {
            executor.submit(download_file, url, dest): (url, dest)
            for url, dest in urls
        }
        
        with tqdm(total=len(urls), desc=desc, unit="file") as pbar:
            for future in as_completed(future_to_url):
                url, dest = future_to_url[future]
                try:
                    if future.result():
                        downloaded.append(dest)
                    else:
                        failed.append(url)
                except Exception as e:
                    log(f"Exception downloading {url}: {e}", "ERROR")
                    failed.append(url)
                pbar.update(1)
                pbar.set_postfix(ok=len(downloaded), fail=len(failed))
    
    if failed:
        log(f"Failed downloads ({len(failed)}): {failed[:5]}...", "WARN")
    
    return downloaded

# ── HuggingFace Dataset Download ───────────────────────────────────
def download_huggingface_dataset(
    repo_id: str,
    tracker: DownloadTracker,
    dataset_name: str,
    target_limit: int,
    label_map: Dict[str, str],
    output_dir: Path,
    subset: Optional[str] = None,
    split: str = "train",
) -> int:
    """
    Download video files from a HuggingFace dataset.
    
    Uses huggingface_hub to list files, then filters for videos only.
    For datasets with metadata/parquet, inspects structure to find labels.
    """
    try:
        from huggingface_hub import HfApi, hf_hub_download, list_repo_files
    except ImportError:
        log("huggingface_hub not installed. Run: pip install huggingface_hub", "ERROR")
        return 0
    
    log(f"Scanning {repo_id} ...")
    api = HfApi()
    
    try:
        files = list_repo_files(repo_id, repo_type="dataset")
    except Exception as e:
        log(f"Cannot list files for {repo_id}: {e}", "ERROR")
        return 0
    
    # Filter to video files only
    video_files = [f for f in files if any(f.lower().endswith(ext) for ext in VIDEO_EXTENSIONS)]
    
    if not video_files:
        log(f"No video files found in {repo_id}", "WARN")
        return 0
    
    log(f"Found {len(video_files)} video files in {repo_id}")
    
    # Shuffle for random sampling if over limit
    random.shuffle(video_files)
    video_files = video_files[:target_limit * 2]  2x for dedup buffer
    
    # Check for label metadata
    label_source = _detect_label_source(repo_id, files, api)
    
    # Build download list
    downloads = []
    for idx, file_path in enumerate(video_files):
        file_id = f"{dataset_name}_{idx:06d}"
        
        if tracker.is_done(dataset_name, file_id):
            continue
        
        # Determine label
        if label_map == "auto":
            label = _infer_label(file_path, label_source, dataset_name)
        else:
            label = label_map.get("ai", "ai")
        
        ext = Path(file_path).suffix
        dest_name = f"{dataset_name}_{label}_{idx:06d}{ext}"
        dest = output_dir / label / dest_name
        
        tracker.set_label(dataset_name, file_id, label)
        
        # Get direct download URL
        url = f"https://huggingface.co/datasets/{repo_id}/resolve/main/{file_path}"
        downloads.append((url, dest))
    
    log(f"Downloading {len(downloads)} videos to {output_dir} ...")
    downloaded = download_with_progress(downloads, desc=f"{dataset_name}")
    
    # Mark completed
    for url, dest in downloads:
        file_id = Path(dest).stem.split("_")[2] if len(Path(dest).stem.split("_")) > 2 else ""
        if dest.exists():
            tracker.mark_done(dataset_name, file_id, {"path": str(dest), "size": dest.stat().st_size})
        else:
            tracker.mark_failed(dataset_name, file_id, "Download failed")
    
    return len(downloaded)

def _detect_label_source(repo_id: str, files: List[str], api: HfApi) -> Optional[str]:
    """Detect how labels are stored in the dataset."""
    # Check for metadata files
    meta_files = [f for f in files if f.endswith((".json", ".jsonl", ".csv", ".parquet"))]
    
    for mf in meta_files:
        if "metadata" in mf.lower() or "label" in mf.lower() or "train" in mf.lower():
            return mf
    
    # Check for folder-based labels
    folders = set()
    for f in files:
        parts = f.split("/")
        if len(parts) > 1:
            folders.add(parts[0])
    
    label_like = {"ai", "fake", "real", "generated", "synthetic", "authentic", "0", "1", "true", "false"}
    if any(f.lower() in label_like for f in folders):
        return "folder"
    
    return None

def _infer_label(file_path: str, label_source: Optional[str], dataset_name: str) -> str:
    """Infer AI/real label from file path or dataset structure."""
    path_lower = file_path.lower()
    
    # Folder-based inference
    parts = file_path.split("/")
    for part in parts[:-1]:
        p = part.lower()
        if p in {"ai", "fake", "generated", "synthetic", "sora", "gen", "1"}:
            return "ai"
        if p in {"real", "authentic", "orig", "original", "0", "true"}:
            return "real"
    
    # Filename-based inference
    if any(x in path_lower for x in ["_ai_", "_fake_", "_gen_", "_synth_", "sora", "gen-"]):
        return "ai"
    
    # Default based on dataset
    if dataset_name in {"shareveo3", "kling"}:
        return "ai"
    
    if dataset_name == "deepaction":
        # DeepAction has both — use folder structure if available
        for part in parts:
            if "deepfake" in part.lower() or "manipulated" in part.lower():
                return "ai"
        return "real"  # Conservative default
    
    if dataset_name == "synthvid":
        # Synth-Vid-Detect is mixed
        for part in parts:
            if "synth" in part.lower() or "ai" in part.lower():
                return "ai"
        return "real"
    
    return "ai"  # Default conservative for unknown

# ── Pexels / Pixabay Real Videos ──────────────────────────────────
def download_pexels_videos(
    api_key: str,
    tracker: DownloadTracker,
    query: str = "random",
    per_page: int = 80,
    target: int = 500,
    output_dir: Path = REAL_DIR / "pexels",
) -> int:
    """Download real videos from Pexels API."""
    if not api_key:
        log("No Pexels API key. Set PEXELS_API_KEY env var.", "WARN")
        return 0
    
    headers = {"Authorization": api_key}
    downloaded = 0
    page = 1
    
    ensure_dir(output_dir)
    
    while downloaded < target:
        url = f"https://api.pexels.com/videos/search?query={query}&per_page={per_page}&page={page}"
        try:
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            
            videos = data.get("videos", [])
            if not videos:
                break
            
            downloads = []
            for idx, video in enumerate(videos):
                if downloaded >= target:
                    break
                
                # Get best quality MP4
                video_files = video.get("video_files", [])
                mp4_files = [f for f in video_files if f.get("file_type") == "video/mp4"]
                if not mp4_files:
                    continue
                
                # Prefer medium quality (balance size vs quality)
                best = min(mp4_files, key=lambda x: abs(x.get("width", 640) - 640))
                video_url = best.get("link")
                
                if not video_url:
                    continue
                
                vid_id = f"pexels_{video['id']}"
                if tracker.is_done("pexels", vid_id):
                    downloaded += 1
                    continue
                
                dest = output_dir / f"pexels_{video['id']}.mp4"
                downloads.append((video_url, dest))
                downloaded += 1
            
            if downloads:
                results = download_with_progress(downloads, desc=f"Pexels p{page}")
                for url, dest in downloads:
                    vid_id = f"pexels_{dest.stem.split('_')[1]}"
                    if dest.exists():
                        tracker.mark_done("pexels", vid_id, {"path": str(dest)})
                    else:
                        tracker.mark_failed("pexels", vid_id, "Download failed")
                        downloaded -= 1
            
            page += 1
            time.sleep(0.5)  # Rate limit
            
        except Exception as e:
            log(f"Pexels API error: {e}", "ERROR")
            break
    
    return downloaded

def download_pixabay_videos(
    api_key: str,
    tracker: DownloadTracker,
    query: str = "nature",
    per_page: int = 50,
    target: int = 500,
    output_dir: Path = REAL_DIR / "pixabay",
) -> int:
    """Download real videos from Pixabay API."""
    if not api_key:
        log("No Pixabay API key. Set PIXABAY_API_KEY env var.", "WARN")
        return 0
    
    downloaded = 0
    page = 1
    
    ensure_dir(output_dir)
    
    while downloaded < target:
        url = (
            f"https://pixabay.com/api/videos/"
            f"?key={api_key}&q={query}&per_page={per_page}&page={page}"
        )
        try:
            resp = requests.get(url, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            
            videos = data.get("hits", [])
            if not videos:
                break
            
            downloads = []
            for idx, video in enumerate(videos):
                if downloaded >= target:
                    break
                
                # Get medium quality
                video_url = video.get("videos", {}).get("medium", {}).get("url")
                if not video_url:
                    video_url = video.get("videos", {}).get("small", {}).get("url")
                
                if not video_url:
                    continue
                
                vid_id = f"pixabay_{video['id']}"
                if tracker.is_done("pixabay", vid_id):
                    downloaded += 1
                    continue
                
                dest = output_dir / f"pixabay_{video['id']}.mp4"
                downloads.append((video_url, dest))
                downloaded += 1
            
            if downloads:
                results = download_with_progress(downloads, desc=f"Pixabay p{page}")
                for url, dest in downloads:
                    vid_id = f"pixabay_{dest.stem.split('_')[1]}"
                    if dest.exists():
                        tracker.mark_done("pixabay", vid_id, {"path": str(dest)})
                    else:
                        tracker.mark_failed("pixabay", vid_id, "Download failed")
                        downloaded -= 1
            
            page += 1
            time.sleep(0.5)
            
        except Exception as e:
            log(f"Pixabay API error: {e}", "ERROR")
            break
    
    return downloaded

# ── Deduplication ──────────────────────────────────────────────────
def deduplicate_videos(directory: Path, tracker: DownloadTracker) -> Tuple[int, int]:
    """
    Remove duplicate videos within a directory.
    Returns (kept, removed).
    """
    log(f"Deduplicating {directory} ...")
    
    video_files = list(directory.rglob("*"))
    video_files = [f for f in video_files if is_video_file(f)]
    
    if not video_files:
        return 0, 0
    
    hashes: Dict[str, Path] = {}
    removed = 0
    
    for vf in tqdm(video_files, desc="Dedup"):
        try:
            h = get_file_hash(vf)
            if h in hashes:
                # Keep larger file
                existing = hashes[h]
                if vf.stat().st_size > existing.stat().st_size:
                    safe_remove(existing)
                    hashes[h] = vf
                else:
                    safe_remove(vf)
                removed += 1
            else:
                hashes[h] = vf
        except Exception as e:
            log(f"Error hashing {vf}: {e}", "WARN")
    
    log(f"Deduplication: {len(hashes)} kept, {removed} removed")
    return len(hashes), removed

# ── Label Remapping ────────────────────────────────────────────────
def remap_labels() -> Dict[str, int]:
    """
    Remap collected labels to the target label set.
    
    Target labels:
      real, sora, veo, kling, runway, pika, stable_video_diffusion,
      cogvideo, animatediff, videopoet, lumadreammachine
    """
    label_counts: Dict[str, int] = {}
    
    # Walk AI directory
    for label_dir in AI_DIR.iterdir():
        if not label_dir.is_dir():
            continue
        
        label = label_dir.name.lower()
        
        # Map generic labels to specific ones
        label_map = {
            "ai": "ai_unknown",
            "fake": "ai_unknown",
            "gen": "ai_unknown",
            "generated": "ai_unknown",
            "sora": "sora",
            "veo": "veo",
            "kling": "kling",
            "runway": "runway",
            "pika": "pika",
            "svd": "stable_video_diffusion",
            "stable_video_diffusion": "stable_video_diffusion",
            "stable-video-diffusion": "stable_video_diffusion",
            "cogvideo": "cogvideo",
            "cogvideo": "cogvideo",
            "animatediff": "animatediff",
            "animate_diff": "animatediff",
            "videopoet": "videopoet",
            "video_poet": "videopoet",
            "luma": "lumadreammachine",
            "lumadreammachine": "lumadreammachine",
            "luma_dream_machine": "lumadreammachine",
        }
        
        mapped = label_map.get(label, label)
        
        # Count files
        files = [f for f in label_dir.iterdir() if is_video_file(f)]
        label_counts[mapped] = len(files)
    
    # Walk real directory
    real_count = 0
    for label_dir in REAL_DIR.iterdir():
        if not label_dir.is_dir():
            continue
        files = [f for f in label_dir.iterdir() if is_video_file(f)]
        real_count += len(files)
    label_counts["real"] = real_count
    
    return label_counts

# ── Statistics ─────────────────────────────────────────────────────
def print_statistics() -> None:
    """Print dataset statistics."""
    log("=" * 60)
    log("DATASET STATISTICS")
    log("=" * 60)
    
    total_ai = 0
    total_real = 0
    total_size = 0
    
    # AI stats
    log("\nAI Videos:")
    for label_dir in sorted(AI_DIR.iterdir()):
        if not label_dir.is_dir():
            continue
        files = [f for f in label_dir.iterdir() if is_video_file(f)]
        sizes = [f.stat().st_size for f in files]
        total = len(files)
        size_mb = sum(sizes) / (1024 * 1024)
        total_ai += total
        total_size += sum(sizes)
        log(f"  {label_dir.name:30s}: {total:5d} files | {size_mb:8.1f} MB")
    
    # Real stats
    log("\nReal Videos:")
    for label_dir in sorted(REAL_DIR.iterdir()):
        if not label_dir.is_dir():
            continue
        files = [f for f in label_dir.iterdir() if is_video_file(f)]
        sizes = [f.stat().st_size for f in files]
        total = len(files)
        size_mb = sum(sizes) / (1024 * 1024)
        total_real += total
        total_size += sum(sizes)
        log(f"  {label_dir.name:30s}: {total:5d} files | {size_mb:8.1f} MB")
    
    # Totals
    total_all = total_ai + total_real
    total_gb = total_size / (1024 * 1024 * 1024)
    log(f"\n{'='*60}")
    log(f"Total AI:     {total_ai:5d}")
    log(f"Total Real:   {total_real:5d}")
    log(f"Grand Total:  {total_all:5d}")
    log(f"Total Size:   {total_gb:.2f} GB")
    log(f"{'='*60}")

# ── Main ───────────────────────────────────────────────────────────
def main() -> None:
    parser = argparse.ArgumentParser(description="Download hackathon video datasets")
    parser.add_argument("--all", action="store_true", help="Download all configured datasets")
    parser.add_argument("--dataset", choices=list(DATASET_CONFIGS.keys()) + ["pexels", "pixabay"], help="Specific dataset")
    parser.add_argument("--limit", type=int, help="Override target limit")
    parser.add_argument("--dedup", action="store_true", help="Run deduplication after download")
    parser.add_argument("--stats", action="store_true", help="Print statistics")
    parser.add_argument("--pexels-key", default=os.environ.get("PEXELS_API_KEY"), help="Pexels API key")
    parser.add_argument("--pixabay-key", default=os.environ.get("PIXABAY_API_KEY"), help="Pixabay API key")
    args = parser.parse_args()
    
    # Setup directories
    ensure_dir(AI_DIR)
    ensure_dir(REAL_DIR)
    ensure_dir(CACHE_DIR)
    
    tracker = DownloadTracker()
    total_downloaded = 0
    
    # Download AI datasets
    if args.all or args.dataset in DATASET_CONFIGS:
        datasets_to_download = [args.dataset] if args.dataset else list(DATASET_CONFIGS.keys())
        if args.all:
            datasets_to_download = list(DATASET_CONFIGS.keys())
        
        for ds_name in datasets_to_download:
            if ds_name not in DATASET_CONFIGS:
                continue
            
            cfg = DATASET_CONFIGS[ds_name]
            limit = args.limit or cfg["target_limit"]
            
            log(f"\n{'='*60}")
            log(f"Downloading: {ds_name} (limit={limit})")
            log(f"{'='*60}")
            
            out_dir = AI_DIR if cfg["category"] == "ai" else REAL_DIR
            
            count = download_huggingface_dataset(
                repo_id=cfg["repo_id"],
                tracker=tracker,
                dataset_name=ds_name,
                target_limit=limit,
                label_map=cfg["label_map"],
                output_dir=out_dir,
                subset=cfg.get("subset"),
                split=cfg["split"],
            )
            
            total_downloaded += count
            log(f"Downloaded {count} videos for {ds_name}")
    
    # Download real videos from Pexels
    if args.all or args.dataset == "pexels":
        log(f"\n{'='*60}")
        log("Downloading: Pexels real videos")
        log(f"{'='*60}")
        
        # Split across queries for diversity
        queries = ["nature", "city", "people", "technology", "food"]
        per_query = (args.limit or 500) // len(queries)
        
        for query in queries:
            count = download_pexels_videos(
                api_key=args.pexels_key,
                tracker=tracker,
                query=query,
                target=per_query,
                output_dir=REAL_DIR / "pexels",
            )
            total_downloaded += count
            log(f"Downloaded {count} Pexels videos for query '{query}'")
    
    # Download real videos from Pixabay
    if args.all or args.dataset == "pixabay":
        log(f"\n{'='*60}")
        log("Downloading: Pixabay real videos")
        log(f"{'='*60}")
        
        queries = ["travel", "business", "animals", "sports", "music"]
        per_query = (args.limit or 500) // len(queries)
        
        for query in queries:
            count = download_pixabay_videos(
                api_key=args.pixabay_key,
                tracker=tracker,
                query=query,
                target=per_query,
                output_dir=REAL_DIR / "pixabay",
            )
            total_downloaded += count
            log(f"Downloaded {count} Pixabay videos for query '{query}'")
    
    # Deduplication
    if args.dedup or args.all:
        log(f"\n{'='*60}")
        log("Running deduplication ...")
        log(f"{'='*60}")
        
        ai_kept, ai_removed = deduplicate_videos(AI_DIR, tracker)
        real_kept, real_removed = deduplicate_videos(REAL_DIR, tracker)
        
        log(f"AI: {ai_kept} kept, {ai_removed} removed")
        log(f"Real: {real_kept} kept, {real_removed} removed")
    
    # Statistics
    if args.stats or args.all:
        print_statistics()
    
    log(f"\n{'='*60}")
    log(f"Download complete. Total videos: {total_downloaded}")
    log(f"Metadata saved to: {METADATA_FILE}")
    log(f"{'='*60}")

if __name__ == "__main__":
    main()
