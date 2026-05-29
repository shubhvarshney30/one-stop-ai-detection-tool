#!/usr/bin/env python3
"""
dataset_stats.py — Generate detailed dataset statistics for hackathon reporting.

Usage:
    python dataset_stats.py --input data/ --output report.json
    python dataset_stats.py --input data/ --format markdown --output REPORT.md
"""

from __future__ import annotations

import argparse
import json
import subprocess
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from tqdm import tqdm

VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".avi", ".mkv", ".m4v", ".3gp"}

def get_video_duration(path: Path) -> float:
    """Get video duration using ffprobe (if available) or return -1."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=10
        )
        return float(result.stdout.strip())
    except Exception:
        return -1

def analyze_dataset(root: Path) -> dict:
    """Analyze dataset structure and generate statistics."""
    stats = {
        "generated_at": datetime.now().isoformat(),
        "root_path": str(root.absolute()),
        "categories": {},
        "overall": {
            "total_videos": 0,
            "total_size_bytes": 0,
            "total_size_gb": 0,
            "avg_size_mb": 0,
            "total_duration_sec": 0,
            "avg_duration_sec": 0,
        }
    }
    
    total_videos = 0
    total_size = 0
    total_duration = 0
    durations_collected = 0
    
    # Walk directory structure
    for label_dir in sorted(root.iterdir()):
        if not label_dir.is_dir():
            continue
        
        label = label_dir.name
        category_stats = {
            "video_count": 0,
            "size_bytes": 0,
            "size_mb": 0,
            "size_gb": 0,
            "avg_size_mb": 0,
            "durations_sec": [],
            "avg_duration_sec": 0,
            "min_duration_sec": float('inf'),
            "max_duration_sec": 0,
            "subcategories": defaultdict(lambda: {"count": 0, "size": 0}),
        }
        
        video_files = [f for f in label_dir.rglob("*") if f.suffix.lower() in VIDEO_EXTENSIONS]
        
        for vf in tqdm(video_files, desc=f"Analyzing {label}", leave=False):
            size = vf.stat().st_size
            category_stats["video_count"] += 1
            category_stats["size_bytes"] += size
            total_videos += 1
            total_size += size
            
            # Check for subcategory (e.g., data/ai/sora/)
            rel = vf.relative_to(label_dir)
            if len(rel.parts) > 1:
                subcat = rel.parts[0]
                category_stats["subcategories"][subcat]["count"] += 1
                category_stats["subcategories"][subcat]["size"] += size
            
            # Duration (sample first 50 per category to save time)
            if category_stats["video_count"] <= 50:
                dur = get_video_duration(vf)
                if dur > 0:
                    category_stats["durations_sec"].append(dur)
                    total_duration += dur
                    durations_collected += 1
        
        # Calculate category stats
        if category_stats["video_count"] > 0:
            category_stats["size_mb"] = category_stats["size_bytes"] / (1024 * 1024)
            category_stats["size_gb"] = category_stats["size_bytes"] / (1024 * 1024 * 1024)
            category_stats["avg_size_mb"] = category_stats["size_mb"] / category_stats["video_count"]
            
            if category_stats["durations_sec"]:
                category_stats["avg_duration_sec"] = sum(category_stats["durations_sec"]) / len(category_stats["durations_sec"])
                category_stats["min_duration_sec"] = min(category_stats["durations_sec"])
                category_stats["max_duration_sec"] = max(category_stats["durations_sec"])
            else:
                category_stats["min_duration_sec"] = 0
                category_stats["max_duration_sec"] = 0
        
        # Convert defaultdict to dict for JSON serialization
        category_stats["subcategories"] = dict(category_stats["subcategories"])
        stats["categories"][label] = category_stats
    
    # Overall stats
    stats["overall"]["total_videos"] = total_videos
    stats["overall"]["total_size_bytes"] = total_size
    stats["overall"]["total_size_gb"] = total_size / (1024 * 1024 * 1024)
    stats["overall"]["avg_size_mb"] = (total_size / max(total_videos, 1)) / (1024 * 1024)
    stats["overall"]["total_duration_sec"] = total_duration
    stats["overall"]["avg_duration_sec"] = total_duration / max(durations_collected, 1)
    
    return stats

def format_markdown(stats: dict) -> str:
    """Format stats as markdown report."""
    lines = []
    lines.append("# SlopBlock Dataset Report")
    lines.append(f"\nGenerated: {stats['generated_at']}")
    lines.append(f"Path: `{stats['root_path']}`")
    
    lines.append("\n## Overall Summary")
    o = stats["overall"]
    lines.append(f"- **Total Videos:** {o['total_videos']:,}")
    lines.append(f"- **Total Size:** {o['total_size_gb']:.2f} GB")
    lines.append(f"- **Avg Size:** {o['avg_size_mb']:.1f} MB")
    lines.append(f"- **Sampled Duration:** {o['total_duration_sec']/3600:.1f} hours (avg {o['avg_duration_sec']:.1f}s per video)")
    
    lines.append("\n## Category Breakdown")
    lines.append("\n| Category | Videos | Size (GB) | Avg Size (MB) | Avg Duration (s) |")
    lines.append("|----------|--------|-----------|---------------|------------------|")
    
    for label, cat in sorted(stats["categories"].items()):
        lines.append(
            f"| {label:15s} | {cat['video_count']:6d} | "
            f"{cat['size_gb']:9.2f} | {cat['avg_size_mb']:13.1f} | "
            f"{cat['avg_duration_sec']:16.1f} |"
        )
    
    lines.append("\n## Subcategories")
    for label, cat in sorted(stats["categories"].items()):
        if cat["subcategories"]:
            lines.append(f"\n### {label}")
            lines.append("\n| Subcategory | Videos | Size (MB) |")
            lines.append("|-------------|--------|-----------|")
            for sub, subcat in sorted(cat["subcategories"].items()):
                lines.append(
                    f"| {sub:20s} | {subcat['count']:6d} | "
                    f"{subcat['size']/(1024*1024):9.1f} |"
                )
    
    return "\n".join(lines)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True, help="Dataset root directory")
    parser.add_argument("--output", type=Path, help="Output file (JSON or Markdown)")
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    args = parser.parse_args()
    
    if not args.input.exists():
        print(f"Error: {args.input} does not exist")
        return
    
    print(f"Analyzing dataset at {args.input} ...")
    stats = analyze_dataset(args.input)
    
    # Print to console
    print("\n" + "="*60)
    print(f"Dataset Statistics")
    print("="*60)
    print(f"Total Videos: {stats['overall']['total_videos']:,}")
    print(f"Total Size:   {stats['overall']['total_size_gb']:.2f} GB")
    print(f"Avg Size:     {stats['overall']['avg_size_mb']:.1f} MB")
    print()
    print("Category Breakdown:")
    for label, cat in sorted(stats["categories"].items()):
        print(f"  {label:15s}: {cat['video_count']:5d} videos | {cat['size_gb']:6.2f} GB")
    
    # Write output
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.format == "json":
            args.output.write_text(json.dumps(stats, indent=2))
        else:
            args.output.write_text(format_markdown(stats))
        print(f"\nReport written to: {args.output}")

if __name__ == "__main__":
    main()
