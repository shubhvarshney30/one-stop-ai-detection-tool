# Hackathon Video Dataset Pipeline

End-to-end download, deduplication, and frame extraction for SlopBlock's CLIP video detector.

**Target:** 3,000–4,000 videos in 24 hours.  
**Output:** `data/ai/` and `data/real/` ready for CLIP probe training.

---

## Quick Start (5 Commands)

```bash
# 1. Install dependencies
cd scripts
pip install -r requirements.txt

# 2. Set API keys (optional but recommended)
export HF_TOKEN=hf_your_token_here          # HuggingFace (for gated datasets)
export PEXELS_API_KEY=your_pexels_key       # Pexels (500 real videos)
export PIXABAY_API_KEY=your_pixabay_key   # Pixabay (500 real videos)

# 3. Run full pipeline
python pipeline.py --all

# 4. Check report
cat DATASET_REPORT.md

# 5. Start training
cd train_clip_probe
python embed_dataset.py --data-root ../../data --mode browser --augment
```

---

## Target Dataset

| Source | Type | Target | Label | Notes |
|--------|------|--------|-------|-------|
| **DeepAction v1** | Mixed | 1,000 | auto-detect | Deepfakes + real action |
| **Synth-Vid-Detect** | Mixed | 1,000 | auto-detect | Synthetic video detection |
| **ShareVeo3** | AI | 300 | `veo` | Google Veo 3 generations |
| **Kling AI** | AI | 300 | `kling` | Kling AI generations |
| **Pexels** | Real | 500 | `real` | Free stock footage |
| **Pixabay** | Real | 500 | `real` | Free stock footage |
| **TOTAL** | — | **~3,600** | — | |

---

## Step-by-Step Manual Execution

### Step 0: Prerequisites

```bash
# Python 3.10+
python --version

# Install dependencies
cd scripts
pip install -r requirements.txt

# Verify huggingface_hub
python -c "import huggingface_hub; print('OK')"

# Optional: Login to HuggingFace for gated datasets
huggingface-cli login
# Or set token:
export HF_TOKEN=hf_your_token_here
```

### Step 1: Download AI Datasets

```bash
cd scripts

# Download all HuggingFace datasets
python download_datasets.py --dataset deepaction --limit 1000
python download_datasets.py --dataset synthvid --limit 1000
python download_datasets.py --dataset shareveo3 --limit 300
python download_datasets.py --dataset kling --limit 300

# Or all at once:
python download_datasets.py --all --limit 1000
```

**What happens:**
- Connects to HuggingFace via `huggingface_hub`
- Lists all files in dataset repository
- Filters to video files only (`.mp4`, `.webm`, `.mov`, etc.)
- Shuffles and downloads up to `limit` videos
- Saves to `data/ai/<label>/` or `data/real/<label>/`
- Tracks progress in `cache/download_metadata.json` (resume-safe)

**Resume after interruption:**
```bash
python download_datasets.py --dataset deepaction --limit 1000
# Already downloaded files are skipped automatically
```

### Step 2: Download Real Videos (API Keys Required)

```bash
# Pexels (500 videos, 5 diverse queries)
python download_datasets.py --dataset pexels --limit 500 \
    --pexels-key $PEXELS_API_KEY

# Pixabay (500 videos, 5 diverse queries)
python download_datasets.py --dataset pixabay --limit 500 \
    --pixabay-key $PIXABAY_API_KEY

# Or both with --all flag
export PEXELS_API_KEY=xxx
export PIXABAY_API_KEY=yyy
python download_datasets.py --all
```

**Without API keys:** Skip this step. The AI datasets (DeepAction, Synth-Vid) contain real videos mixed in — use those instead. You may end up with ~2,500 videos instead of 3,600, which is still sufficient.

### Step 3: Deduplication

```bash
python download_datasets.py --dedup --stats
```

**What happens:**
- Blake2b hash of first 8KB + last 8KB + file size
- Removes exact duplicates across all folders
- Keeps the larger file if sizes differ
- Prints: `AI: 950 kept, 50 removed` / `Real: 480 kept, 20 removed`

### Step 4: Generate Statistics

```bash
# Markdown report
python dataset_stats.py --input ../data --format markdown --output DATASET_REPORT.md

# JSON for programmatic access
python dataset_stats.py --input ../data --format json --output cache/dataset_stats.json
```

**Output includes:**
- Total videos, total GB, average size
- Per-category breakdown (AI vs Real)
- Subcategory counts (sora, veo, kling, etc.)
- Duration statistics (sampled via ffprobe)

### Step 5: Extract Browser-Identical Frames

```bash
# Extract frames from ALL videos (same logic as extension)
python extract_frames.py \
    --input ../data/ai \
    --output cache/frames/ai \
    --recursive \
    --workers 4 \
    --json-summary cache/frame_extraction_ai.json

python extract_frames.py \
    --input ../data/real \
    --output cache/frames/real \
    --recursive \
    --workers 4 \
    --json-summary cache/frame_extraction_real.json
```

**What happens:**
- Uses `browser_frame_sampler.py` (identical to extension logic)
- 5 frames per video at 320×180
- JPEG quality 72
- Cover-fit resize + deduplication by frame fingerprint
- Saves as `.jpg` files organized by video

**For training:** These frame extractions are a sanity check. The actual training embedder (`embed_dataset.py`) does this automatically during CLIP embedding — no need to pre-extract for training.

---

## Alternative: One-Command Pipeline

```bash
cd scripts
export HF_TOKEN=hf_xxx
export PEXELS_API_KEY=xxx
export PIXABAY_API_KEY=yyy

python pipeline.py --all --workers 6

# Check results
cat DATASET_REPORT.md
```

This runs: Download → Deduplication → Statistics → Frame Extraction.

---

## Troubleshooting

### "No video files found in dataset"

Some HuggingFace datasets store videos in `.zip` or `.tar` archives. Check the dataset page manually:

```bash
# Inspect dataset structure
python -c "
from huggingface_hub import list_repo_files
files = list(list_repo_files('faridlab/deepaction_v1', repo_type='dataset'))
for f in files[:20]:
    print(f)
"
```

If videos are in archives, download manually and extract to `data/ai/`.

### "Rate limited by Pexels/Pixabay"

The script already includes 0.5s delays between pages. If you hit limits:
- Reduce `--limit` to 200 per source
- Use multiple API keys (free tier: 200 requests/hour)
- Or skip API sources and rely on DeepAction/Synth-Vid real videos

### "FFmpeg/ffprobe not found"

Duration statistics require `ffprobe` (part of FFmpeg). Install:

```bash
# Ubuntu/Debian
sudo apt-get install ffmpeg

# macOS
brew install ffmpeg

# Windows
# Download from https://ffmpeg.org/download.html and add to PATH
```

If unavailable, statistics will show `-1` for duration but everything else works.

### "CUDA out of memory during training"

The `embed_dataset.py` script uses CPU by default. To use GPU:

```bash
# It auto-detects CUDA
cd train_clip_probe
python embed_dataset.py --data-root ../../data --mode browser --augment
```

If GPU runs OOM, reduce batch size or use `--mode native` (full-resolution, slower but no CLIP memory issues).

### "Download interrupted / network failure"

All downloads are resume-safe:
- Partial files saved as `.tmp`
- Metadata JSON tracks completed downloads
- Re-run the same command — completed files are skipped

---

## Expected Directory Structure After Completion

```
data/
├── ai/
│   ├── sora/              ← if detected from DeepAction/Synth-Vid labels
│   ├── veo/               ← from ShareVeo3
│   ├── kling/             ← from Kling AI
│   ├── runway/            ← if detected from mixed datasets
│   ├── pika/              ← if detected
│   ├── deepfake/          ← from DeepAction v1
│   └── ai_unknown/        ← unlabeled AI videos
│
└── real/
    ├── pexels/            ← from Pexels API
    ├── pixabay/           ← from Pixabay API
    └── real_unknown/      ← real videos from mixed datasets

cache/
├── download_metadata.json ← resume tracking
├── dataset_stats.json     ← statistics
├── frame_extraction_*.json ← frame extraction summaries
└── frames/                ← extracted frames (optional)
    ├── ai/
    └── real/
```

---

## Training After Download

Once dataset is ready, train the CLIP probe:

```bash
cd scripts/train_clip_probe

# 1. Embed all videos with CLIP (2–4 hours for 3,600 videos on GPU)
python embed_dataset.py \
    --data-root ../../data \
    --mode browser \
    --augment \
    --resume

# 2. Train probe (30 seconds)
python train_probe.py \
    --cache cache/train_embs_browser.pkl \
    --out cache/clip_probe_browser.joblib

# 3. Calibrate thresholds (10 seconds)
python calibrate_threshold.py \
    --cache cache/train_embs_browser.pkl \
    --model cache/clip_probe_browser.joblib

# 4. Export for extension (instant)
python export_probe.py \
    --model cache/clip_probe_browser.joblib \
    --out ../../models/clip_video_probe.json

# 5. Restart SlopBlock — new probe is live
cd ../..
npm start
```

---

## File Reference

| Script | Purpose | Called By |
|--------|---------|-----------|
| `download_datasets.py` | Downloads from HuggingFace + APIs | Manual / `pipeline.py` |
| `dataset_stats.py` | Generates reports (JSON + Markdown) | Manual / `pipeline.py` |
| `extract_frames.py` | Browser-identical frame extraction | Manual / `pipeline.py` |
| `pipeline.py` | Master orchestrator | Manual |
| `train_clip_probe/embed_dataset.py` | CLIP embedding for training | Manual |
| `train_clip_probe/train_probe.py` | Logistic regression training | Manual |
| `train_clip_probe/calibrate_threshold.py` | Threshold optimization | Manual |
| `train_clip_probe/export_probe.py` | Export to extension JSON | Manual |

---

## API Key Setup

### HuggingFace (for gated datasets)
1. Create account: https://huggingface.co/join
2. Get token: https://huggingface.co/settings/tokens
3. `export HF_TOKEN=hf_...`

### Pexels (500 free videos/month)
1. Sign up: https://www.pexels.com/join/
2. API key: https://www.pexels.com/api/
3. `export PEXELS_API_KEY=...`

### Pixabay (free)
1. Sign up: https://pixabay.com/accounts/register/
2. API key: https://pixabay.com/api/docs/
3. `export PIXABAY_API_KEY=...`

---

**Questions?** Check `cache/download_metadata.json` for per-file status if anything fails.
