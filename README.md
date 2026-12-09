# TANVIR AI DRAMA CUTTER

Mobile-friendly personal video cutter. Backend requires Python 3.11, FFmpeg and enough RAM/disk for long videos.

## Deploy
This repository includes a Dockerfile and Render Blueprint. Create a Render Web Service from this repository and select the Docker runtime. Video processing is CPU/RAM intensive; use a paid persistent server with adequate disk. Free web instances are not suitable for hour-long video processing and may sleep or run out of memory/storage.

## Local
Install FFmpeg, then `pip install -r requirements.txt`, then `uvicorn app:app --host 0.0.0.0 --port 8000`.

## Important limitations
- Transcription uses faster-whisper; first run downloads the selected model.
- Current selection ranks dialogue-rich 90-second windows using transcript word density and simple cue-word heuristics. It is NOT true human-level plot understanding and may omit context or select scenes imperfectly.
- The output duration is approximate, not guaranteed to be exactly 30/40 minutes.
- Job state is in memory and temporary files are stored on local disk; a restart loses job state. Use one user/job at a time.
- No login is configured. Keep the deployed URL private. Do not upload copyrighted material unless you have permission.
