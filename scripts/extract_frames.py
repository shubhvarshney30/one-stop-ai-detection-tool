#!/usr/bin/env python3
"""
extract_frames.py — Extract browser-identical frames from downloaded videos.
Uses the same sampling logic as the extension (5 frames, 320x180, JPEG q72).

Usage:
    python extract_frames.py --input data/ai --output cache/frames/ai
    python extract_frames.py --input data/ --output cache/frames --recursive
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from tqdm import tqdm

# Import the browser frame sampler from train_clip_probe
sys.path.insert(0, str(Path(__file__).parent / "train_clip_probe"))
from browser_frame_sampler import sample_browser_frames, frames_to_jpeg_buffers

VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".avi", ".mkv", ".m4v"}


def process_video(video_path: Path, output_dir: Path) -> dict:
    """Extract frames from a single video."""
    result = {
        "source": str(video_path),
        "output_dir": str(output_dir),
        "frames_extracted": 0,
        "frame_paths": [],
        "error": None,
    }
    
    try:
        frames = sample_browser_frames(str(video_path))
        if not frames:
            result["error"] = "No frames extracted (too short or invalid)"
            return result
        
        # Save as base64-encoded JPEGs (same as extension sends to server)
        buffers = frames_to_jpeg_buffers(frames)
        
        video_stem = video_path.stem
        output_subdir = output_dir / video_stem
        output_subdir.mkdir(parents=True, exist_ok=True)
        
        for i, buf in enumerate(buffers):
            frame_path = output_subdir / f"frame_{i:03d}.jpg"
            frame_path.write_bytes(buf)
            result["frame_paths"].append(str(frame_path))
        
        result["frames_extracted"] = len(buffers)
        
    except Exception as e:
        result["error"] = str(e)
    
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True, help="Input video directory")
    parser.add_argument("--output", type=Path, required=True, help="Output frames directory")
    parser.add_argument("--recursive", action="store_true", help="Recursively find videos")
    parser.add_argument("--workers", type=int, default=4, help="Parallel workers")
    parser.add_argument("--limit", type=int, help="Max videos to process")
    parser.add_argument("--json-summary", type=Path, help="Write JSON summary")
    args = parser.parse_args()
    
    # Find all videos
    if args.recursive:
        videos = [f for f in args.input.rglob("*") if f.suffix.lower() in VIDEO_EXTENSIONS]
    else:
        videos = [f for f in args.input.iterdir() if f.suffix.lower() in VIDEO_EXTENSIONS]
    
    if not videos:
        print(f"No videos found in {args.input}")
        return
    
    if args.limit and len(videos) > args.limit:
        videos = videos[:args.limit]
    
    print(f"Found {len(videos)} videos. Extracting frames to {args.output} ...")
    
    args.output.mkdir(parents=True, exist_ok=True)
    
    results = []
    success_count = 0
    fail_count = 0
    total_frames = 0
    
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(process_video, v, args.output): v
            for v in videos
        }
        
        for future in tqdm(as_completed(futures), total=len(videos), desc="Extracting"):
            video = futures[future]
            try:
                result = future.result()
                results.append(result)
                
                if result["error"]:
                    fail_count += 1
                else:
                    success_count += 1
                    total_frames += result["frames_extracted"]
                    
            except Exception as e:
                results.append({"source": str(video), "error": str(e)})
                fail_count += 1
    
    print(f"\n{'='*60}")
    print(f"Frame Extraction Complete")
    print(f"{'='*60}")
    print(f"Videos processed: {len(videos)}")
    print(f"Successful:       {success_count}")
    print(f"Failed:           {fail_count}")
    print(f"Total frames:     {total_frames}")
    print(f"Avg frames/video: {total_frames/max(success_count,1):.1f}")
    
    if args.json_summary:
        args.json_summary.parent.mkdir(parents=True, exist_ok=True)
        args.json_summary.write_text(json.dumps({
            "videos_processed": len(videos),
            "successful": success_count,
            "failed": fail_count,
            "total_frames": total_frames,
            "results": results,
        }, indent=2))
        print(f"Summary written to: {args.json_summary}")


if __name__ == "__main__":
    main()
