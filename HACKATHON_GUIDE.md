# SlopBlock — Hackathon Execution Guide

**Goal:** Get text, image, comment, and video detection working for demo in 2-3 days.

**Time allocation:**
- Text + comment detection: 6 hours (polish, test, fix)
- Image detection: 2 hours (already works, just verify)
- Video detection: 4-6 hours (optional, train probe)
- Demo prep: 4 hours (find real slop, record video, write README)

---

## Already Working (Test These First)

### 1. Text Detection (Articles, Blogs, Docs)
- `npm start` → open any blog → look for blurred cards with "AI Text 85%"
- Working on: Medium, Substack, generic article sites

### 2. Image Detection
- Blurs AI-generated images on Twitter/X, LinkedIn, news sites
- Uses ONNX models (already downloaded)

### 3. YouTube Comment Bot Detection
- Open YouTube video with comments → scroll down
- Bot comments get orange/red border badges
- Tracked patterns: "first", "🔥🔥🔥", "sub to my channel", duplicate comments

### 4. Platform-Specific
- Amazon reviews, Reddit comments, Trustpilot, Steam reviews
- Generic `.comment` / `.review` CSS selectors

---

## Quick Test Checklist (Do This Now)

```bash
npm start
# Open browser to:
# 1. https://medium.com/tag/artificial-intelligence
# 2. https://www.youtube.com/watch?v=any_video_with_comments
# 3. https://twitter.com (with AI images)
# Check console for errors
```

If something doesn't work → fix it. Don't train anything until core detection works.

---

## Video Detection (Optional, Do Only If Time)

Current state:
- Existing probe catches Sora/Runway deepfake-style videos
- Misses 3D renders, AI animation (training distribution gap)

### Quick Path (4-6 hours)

```bash
# Step 1: Download labeled AI videos (~2 hours)
python scripts/hackathon_download.py --all
# Gets 2,600+ labeled videos from DeepAction v1 + archives

# Step 2: Train probe (~2 hours on GPU, 6-8 hours on CPU)
python scripts/train_video_probe.py --data-root data --mode browser --augment

# Step 3: Restart app
npm start
```

### If No Time for Video

Use the existing probe. Find a Sora video on YouTube that it DOES catch and demo that.
For the lemon video (3D render), say: "Known gap — our probe was trained on deepfakes,
not 3D renders. We're actively expanding the training set."

**Honesty about limitations scores more hackathon points than pretending perfection.**

---

## Files That Matter

| File | Purpose | Status |
|------|---------|--------|
| `extension/content.js` | Browser detection logic | ✅ Core feature, keep improving |
| `classifier.js` | Server-side scoring | ✅ Bot detection + text scoring |
| `service.js` | API endpoints | ✅ Handles classify, image, video |
| `state.js` | App state + counters | ✅ Tracks blocked counts |
| `models/clip_video_probe.json` | Video probe weights | ⚠️ Exists but needs retraining |
| `scripts/hackathon_download.py` | Dataset downloader | 🆕 Use if retraining video |
| `scripts/train_video_probe.py` | Training wrapper | 🆕 Use if retraining video |
| `scripts/train_clip_probe/` | Original training scripts | ✅ Already existed, keep |

---

## What NOT to Do

❌ Don't build a dataset statistics dashboard  
❌ Don't implement Pexels/Pixabay API downloads  
❌ Don't write deduplication algorithms  
❌ Don't create pipeline orchestration scripts  
❌ Don't optimize for 3,600 videos if 200 works for demo  

**Rule:** If it doesn't improve the demo, skip it.

---

## Demo Content (Find These Now)

### For Text Detection
- Medium article that's clearly AI-generated (search "AI content" or click AI slop)
- ProductHunt description that's just buzzwords
- SEO blog post with no substance

### For Comment Detection
- YouTube video about bots/scams (lots of bot comments)
- Popular music video (first! early! notification squad!)
- Reddit thread about AI (watch for humans discussing AI vs actual bots)

### For Image Detection
- Twitter/X thread with AI-generated "photos"
- LinkedIn post with AI headshots

### For Video Detection (If Retrained)
- Sora showcase video
- HeyGen avatar video
- Your own AI-generated clip from Runway

---

## Submission Checklist

- [ ] Tool installs with single command (`npm start`)
- [ ] Detection works on real websites (test 3+ sites)
- [ ] No console errors on major platforms
- [ ] README explains detection approach
- [ ] 2-3 minute demo video recorded
- [ ] GitHub repo public with clean history
- [ ] Submitted before deadline

**Bonus points to aim for:**
- [ ] Live Fire: Show it catching real slop from live browsing (not pre-loaded)
- [ ] Cross-Track: Text + image + comment detection all in one extension
- [ ] Bake-Off: Run against 10 known AI + 10 known human samples, report accuracy

---

## Emergency Contacts

- Discord: Hackathon Raptors
- Deadline: Jun 1, 2026 @ 10:00 UTC
- Prize: $1,800 total, 1st place $800

**Focus on shipping. Perfect is the enemy of submitted.**
