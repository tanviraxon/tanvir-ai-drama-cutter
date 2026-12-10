import os, uuid, json, shutil, subprocess, threading, time
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

BASE = Path(__file__).parent
DATA = Path(os.getenv("DATA_DIR", "/tmp/tanvir-drama-cutter"))
UPLOADS, OUTPUTS = DATA / "uploads", DATA / "outputs"
UPLOADS.mkdir(parents=True, exist_ok=True); OUTPUTS.mkdir(parents=True, exist_ok=True)
MAX_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(4 * 1024**3)))
JOBS = {}
LOCK = threading.Lock()
app = FastAPI(title="TANVIR AI DRAMA CUTTER")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

def run(cmd, timeout=None):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
    if p.returncode: raise RuntimeError((p.stderr or "Command failed")[-3500:])
    return p.stdout

def duration(path):
    out = run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)])
    return float(out.strip())

def transcribe(path):
    # Lazy import keeps the web UI responsive while the model downloads on first job.
    from faster_whisper import WhisperModel
    model_name = os.getenv("WHISPER_MODEL", "tiny")
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(path), vad_filter=True, beam_size=1)
    return [{"start": float(s.start), "end": float(s.end), "text": s.text.strip()} for s in segments if s.text.strip()]

def rank_windows(transcript, total, target):
    # Score dialogue-rich 90-second windows; prioritize coherent speech density and
    # emotional/story cue words. This is a heuristic, not human-level plot understanding.
    window = 90.0
    cues = ("কিন্তু","তাই","কারণ","ভালোবাস","ক্ষমা","মাফ","মারা","বিয়ে","বিয়ে","সত্যি","জান","কেন","না","হ্যাঁ","দুঃখ","কাঁদ","রাগ","ফিরে","প্রতিশোধ","সমস্যা","সমাধান",
            "but","because","love","sorry","truth","why","know","no","yes","cry","angry","return","revenge","problem","help","father","mother")
    bins = []
    t = 0.0
    while t < total:
        e = min(total, t + window)
        speech = [s for s in transcript if s["end"] > t and s["start"] < e]
        words = sum(len(s["text"].split()) for s in speech)
        text = " ".join(s["text"].lower() for s in speech)
        cue = sum(text.count(k) for k in cues)
        score = words + cue * 8
        if words: bins.append({"start": max(0,t-3), "end": min(total,e+3), "score": score})
        t += window
    bins.sort(key=lambda x: x["score"], reverse=True)
    chosen, used = [], 0.0
    for b in bins:
        length = b["end"] - b["start"]
        if used + length <= target * 1.03:
            chosen.append(b); used += length
        if used >= target * 0.98: break
    if used < target * 0.55:
        raise RuntimeError("পর্যাপ্ত কথোপকথন পাওয়া যায়নি। অন্য ভিডিও বা ছোট আউটপুট সময় দিয়ে চেষ্টা করুন।")
    return sorted(chosen, key=lambda x:x["start"])

def process(job_id, src, target):
    try:
        with LOCK: JOBS[job_id]["status"] = "processing"; JOBS[job_id]["message"] = "ভিডিওর অডিও থেকে কথোপকথন বিশ্লেষণ হচ্ছে…"
        total = duration(src)
        transcript = transcribe(src)
        with LOCK: JOBS[job_id]["message"] = "গুরুত্বপূর্ণ কথোপকথনের অংশ নির্বাচন হচ্ছে…"
        clips = rank_windows(transcript, total, target)  # target is already seconds
        work = DATA / job_id; work.mkdir(exist_ok=True)
        parts = []
        for i, c in enumerate(clips):
            part = work / f"part_{i:04d}.mp4"
            run(["ffmpeg","-y","-ss",str(c["start"]),"-i",str(src),"-t",str(c["end"]-c["start"]),"-map","0:v:0","-map","0:a?","-c:v","libx264","-preset","veryfast","-crf","23","-c:a","aac","-movflags","+faststart",str(part)], timeout=7200)
            parts.append(part)
            with LOCK: JOBS[job_id]["message"] = f"ভিডিও কাটিং হচ্ছে… {i+1}/{len(clips)}"
        concat = work / "concat.txt"
        concat.write_text("".join("file '"+str(p).replace("'","'\\''")+"'\n" for p in parts), encoding="utf-8")
        out = OUTPUTS / f"{job_id}.mp4"
        run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(concat),"-c","copy","-movflags","+faststart",str(out)], timeout=7200)
        actual = duration(out)
        with LOCK:
            JOBS[job_id].update(status="done", message="সম্পন্ন", download=f"/download/{job_id}", output_minutes=round(actual/60,1), clips=len(parts))
    except Exception as e:
        with LOCK: JOBS[job_id].update(status="error", message=str(e)[:1200])
    finally:
        try: Path(src).unlink(missing_ok=True)
        except Exception: pass

@app.get("/", response_class=HTMLResponse)
def home(): return (BASE / "static" / "index.html").read_text(encoding="utf-8")

@app.post("/api/jobs")
async def create_job(video: UploadFile = File(...), minutes: int = Form(...)):
    if minutes not in (30,40): raise HTTPException(400, "৩০ বা ৪০ মিনিট নির্বাচন করুন")
    suffix = Path(video.filename or "").suffix.lower()
    if suffix not in (".mp4",".mov",".mkv",".webm",".m4v",".avi"): raise HTTPException(400,"সমর্থিত ভিডিও ফরম্যাট দিন")
    jid = uuid.uuid4().hex[:12]; dest = UPLOADS / f"{jid}{suffix}"
    size = 0
    try:
        with dest.open("wb") as f:
            while chunk := await video.read(1024*1024):
                size += len(chunk)
                if size > MAX_BYTES: raise HTTPException(413,"ভিডিও ৪ GB সীমা ছাড়িয়েছে")
                f.write(chunk)
    except Exception:
        dest.unlink(missing_ok=True); raise
    JOBS[jid] = {"status":"queued","message":"কাজের সারিতে যোগ হয়েছে"}
    threading.Thread(target=process,args=(jid,dest,minutes*60),daemon=True).start()
    return {"id":jid}


@app.post("/api/uploads")
async def begin_upload(filename: str = Form(...), size: int = Form(...)):
    suffix = Path(filename).suffix.lower()
    if suffix not in (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"):
        raise HTTPException(400, "সমর্থিত ভিডিও ফরম্যাট দিন")
    if size <= 0 or size > MAX_BYTES:
        raise HTTPException(413, "ভিডিওর সাইজ সীমার বাইরে")
    uid = uuid.uuid4().hex[:16]
    folder = DATA / "chunks" / uid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "meta.json").write_text(json.dumps({"filename": Path(filename).name, "size": size}), encoding="utf-8")
    return {"upload_id": uid, "chunk_size": 5 * 1024 * 1024}

@app.post("/api/uploads/{uid}/chunk")
async def upload_chunk(uid: str, index: int = Form(...), chunk: UploadFile = File(...)):
    folder = DATA / "chunks" / uid
    if not folder.exists() or index < 0 or index > 2000:
        raise HTTPException(404, "আপলোড সেশন পাওয়া যায়নি")
    dest = folder / f"{index:05d}.part"
    data = await chunk.read(6 * 1024 * 1024)
    if not data or len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "অবৈধ বা অতিরিক্ত বড় chunk")
    dest.write_bytes(data)
    return {"ok": True, "index": index}

@app.post("/api/uploads/{uid}/complete")
async def complete_upload(uid: str, minutes: int = Form(...), chunks: int = Form(...)):
    folder = DATA / "chunks" / uid
    meta_path = folder / "meta.json"
    if not meta_path.exists():
        raise HTTPException(404, "আপলোড সেশন পাওয়া যায়নি")
    if minutes not in (30, 40) or chunks < 1 or chunks > 2000:
        raise HTTPException(400, "কাটিং সময় বা chunk তথ্য ভুল")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    suffix = Path(meta["filename"]).suffix.lower()
    jid = uuid.uuid4().hex[:12]
    dest = UPLOADS / f"{jid}{suffix}"
    written = 0
    try:
        with dest.open("wb") as out:
            for i in range(chunks):
                part = folder / f"{i:05d}.part"
                if not part.exists():
                    raise HTTPException(400, f"ভিডিওর অংশ {i+1} পাওয়া যায়নি; আবার আপলোড করুন")
                with part.open("rb") as src:
                    shutil.copyfileobj(src, out)
                    written += part.stat().st_size
        if written != int(meta["size"]):
            raise HTTPException(400, "ভিডিও আপলোড অসম্পূর্ণ হয়েছে; আবার চেষ্টা করুন")
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    JOBS[jid] = {"status":"queued", "message":"ভিডিও সম্পূর্ণ আপলোড হয়েছে; কাজ শুরু হচ্ছে"}
    threading.Thread(target=process, args=(jid, dest, minutes*60), daemon=True).start()
    return {"id": jid}

@app.get("/api/jobs/{jid}")
def job_status(jid: str):
    if jid not in JOBS: raise HTTPException(404,"কাজ পাওয়া যায়নি")
    return JOBS[jid]

@app.get("/download/{jid}")
def download(jid: str):
    p = OUTPUTS / f"{jid}.mp4"
    if not p.exists(): raise HTTPException(404,"ফাইল এখনো তৈরি হয়নি")
    return FileResponse(p, media_type="video/mp4", filename=f"TANVIR_CUT_{jid}.mp4")

@app.get("/health")
def health(): return {"ok":True}
