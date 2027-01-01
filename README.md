# Sunspot Monitor

A student research system for detecting dark sunspots in NASA solar imagery, estimating sunspot numbers, displaying daily observations, and exploring solar activity.

**Research only:** the activity level is an experimental indicator, not an official flare forecast or warning.

## 1. Project architecture

- **React / Vite:** dashboard, detection viewer, X-ray flux, risk guide, archive, and analytics.
- **Flask:** read-only API for stored observations, validation, flare history and solar images; retrieves X-ray flux from NOAA.
- **OpenCV:** daily detection and grouping of dark sunspots.
- **Calibration and activity model:** `models/calibration.json` and `models/risk_model.json`.
- **MongoDB Atlas:** daily observations, official estimates, validation, flares and processed images.
- **GitHub Actions:** scheduled daily processing at 13:30 UTC (7:00 PM IST). The expected solar observation is requested for 12:00 UTC (5:30 PM IST).
- **YOLOv8:** an experimental comparison model, not required for the deployed daily detector.

## 2. What you receive

| File / folder | Purpose |
| --- | --- |
| Private GitHub repository | Application, scripts, workflow, static archive assets and runtime model JSON files |
| `sunspot-handover-20270101-131400.archive.gz` | Initial database snapshot, including two recovered date-specific solar images |
| `sunspot-research-data.zip` | Research data (extracts into `data/`), including images, labels, splits, CSVs, and the original dataset ZIP |
| `research-models/yolo_v1.pt` | Optional YOLO comparison weights |
| `scripts/restore_database.py` | Safe initialization of a new empty Atlas database |

The large research dataset and YOLO weights are not necessary to start the dashboard or run the daily OpenCV job. Keep their original attribution and licensing information. Obtain permission for any third-party files not licensed for redistribution.

## 3. Prerequisites

Install:
- Python 3.11 (matches the GitHub workflow; local testing also used Python 3.10.10).
- Node.js 24.x (local test: 24.19.0) with npm.
- Git.
- MongoDB Database Tools, including `mongorestore`, for the initial restore.
- Your own GitHub, MongoDB Atlas, and hosting accounts.

MongoDB Database Tools: https://www.mongodb.com/try/download/database-tools

Do not use or share another person's database credentials. If a secret is accidentally committed, rotate it before proceeding.

## 4. Get the source and install dependencies

Clone the private repository using your own GitHub access, then open the repository root in VS Code. On Windows, in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r app/requirements.txt

cd web
npm ci
cd ..
```

The original requirements use unpinned packages; if dependency compatibility issues arise, resolve them and record known-working versions rather than assuming a future release works unchanged. Gunicorn is used only for the hosted Linux backend, not for starting Flask locally on Windows.

## 5. Create your own MongoDB Atlas deployment

1. Create a project and database cluster in your Atlas account.
2. Create a strong password-based database user with permission to restore data into a new database named `sunspot`. This is a database user, not your Atlas login.
3. Add your current public IP address to the Atlas network access list. Do not allow every IP unless you have explicitly assessed and accepted the security risk.
4. Obtain the Python driver connection string from Atlas. URL-encode special characters in the database username/password if needed.
5. In the repository root, copy the example settings to an untracked local file:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set these values locally (replace the blank URI with your own Atlas driver connection string):

```dotenv
MONGODB_URI=
MONGODB_DB=sunspot
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Never commit `.env`, never paste it into chat, and never put MongoDB credentials in a Vite environment variable.

### Restore the existing project data once

Download the database archive shared privately with you. Keep it outside the Git repository. Confirm the tools are available:

```powershell
mongorestore --version
```

From the repository root, run the included helper. Replace the example path with your downloaded archive's actual path:

```powershell
.\.venv\Scripts\python.exe scripts/restore_database.py "C:\path\to\sunspot-handover-20270101-131400.archive.gz"
```

The helper reads the private root `.env`, checks that the destination is empty, maps `sunspot_test.*` in the archive to your own configured database, and uses Atlas's `admin` authentication database. It never uses `--drop`, never prints the URI and stops on errors. Do not run it against someone else's database.

Verify the output against these known handover records: 22 daily documents, 31 official estimate documents, 135 flare documents, 549 validation documents, one legacy latest-image document, and two newly archived images. The test collection was empty. The archive may be replaced by a newer snapshot; in that case use that snapshot's counts. Some historical images were not retained by the original system, so not every date has a matching thumbnail.

After verifying the restore, use separate least-privilege credentials: a read-only database user for the Flask API, and a read/write user restricted to `sunspot` for the scheduled job. Revoke temporary restore access when finished.

## 6. Run the website locally

From the repository root, use two terminals.

Terminal A:
```powershell
.\.venv\Scripts\python.exe app/main.py
```

Terminal B:
```powershell
cd web
Copy-Item .env.example .env.local
npm run dev
```

The frontend's local API URL is `http://127.0.0.1:5000`. Open http://localhost:5173. If the frontend selects a different port, update `CORS_ORIGINS` to match and restart Flask.

Verify:
- http://127.0.0.1:5000/api/today
- http://127.0.0.1:5000/api/history?days=7
- http://127.0.0.1:5000/api/validation
- http://127.0.0.1:5000/api/image
- http://127.0.0.1:5000/api/xray?range=1d

Check both visual themes, chart data, archive playback and latest image. Unavailable historical images should be labeled unavailable rather than substituted with an image from another day.

## 7. Enable daily updates on GitHub

Use a repository owned by your account so that you control deployment, secrets and workflow scheduling.

In the repository's Settings → Secrets and variables → Actions, configure:

| Type | Name | Value |
| --- | --- | --- |
| Repository secret | `MONGODB_URI` | Your own Atlas connection URI (read/write user scoped to the project database) |
| Repository variable | `MONGODB_DB` | `sunspot` |

The workflow is `.github/workflows/daily.yml`. Confirm it is present on the repository's default branch and enable Actions if required. The cron schedule `30 13 * * *` requests a daily run at 7 PM IST. Actual starts may be delayed. GitHub-hosted runners can have changing outbound IPs; configure authorized network connectivity to Atlas. Prefer a runner with a trusted fixed outbound IP or another secure supported connection if possible. Do not blindly open access to every IP; if considering broad public access, evaluate the risk, use strong separate scoped credentials and monitor access.

For the first manual test, open Actions → daily-sunspot → Run workflow after the expected solar observation time (5:30 PM IST; ideally at or after the normal 7 PM run). Confirm the run logs, database date/status, and image collection, not merely the green workflow badge. If upstream data is unavailable, retain the latest successful observation and investigate before rerunning. No laptop needs to stay on for a correctly configured hosted workflow.

## 8. Deploy the site online with Render (example)

Link your private GitHub repository to your own Render account. Review plan limits and charges before selecting a service. Free hosting, where available, may sleep when idle and have a cold start.

### Flask backend — Web Service

| Setting | Value |
| --- | --- |
| Runtime | Python |
| Root Directory | `app` |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn --bind 0.0.0.0:$PORT main:app` |
| Python version | 3.11, if configured through the host's supported version setting |

Environment variables:
- `MONGODB_URI`: your Atlas read-only API user's connection string (secret).
- `MONGODB_DB`: `sunspot`.
- `CORS_ORIGINS`: the exact deployed frontend origin, no trailing slash; add localhost only if needed.

Allow the backend service's outbound IP ranges in Atlas as appropriate. Render documents these ranges in the service's Connect / Outbound view. Verify the backend URL using `/api/today` before deploying the frontend.

### React frontend — Static Site

| Setting | Value |
| --- | --- |
| Root Directory | `web` |
| Build Command | `npm ci && npm run build` |
| Publish Directory | `dist` |
| Environment variable | `VITE_API_URL` = deployed backend HTTPS origin, no trailing slash |

Vite embeds the API URL at build time. Do not place any credential in this variable. After the frontend URL is available, configure the backend's `CORS_ORIGINS` and redeploy the backend if necessary. The app uses hash-based navigation; normal route changes occur in the client. Test the deployed site on a second device and check the next scheduled observation.

## 9. Optional research and retraining setup

Extract the research archive into the repository root, retaining the `data/` path and structure. Copy `yolo_v1.pt` into `models/` if running the YOLO comparison. Retain `models/calibration.json` and `models/risk_model.json` from the source repository. Review the scripts in `src/` and the dataset YAML for local absolute paths before research runs. YOLO experiments require additional research dependencies (such as Ultralytics/PyTorch); they are intentionally not part of the core dashboard requirements. Verify the training environment and software versions before attempting to reproduce the experiment. Do not run the dataset collection entry point or retrain unless needed.

The daily pipeline uses OpenCV, not the experimental YOLO weights. Training images are not required for scheduled daily downloads.

## 10. Known limitations and sources

- Not an official space-weather alert or forecast. Use authoritative services for operational decisions.
- Very small sunspots may not be detected at the chosen image resolution.
- The comparison model and activity indicator are research results, not validated operational predictions.
- Historical images stored only in the legacy latest-image slot may be missing. Reprocessed images are stored only after their measured count, groups and area match the saved records; they are not guaranteed identical to the original image bytes.
- Daily upstream imagery, flare data and official sunspot estimates can be delayed or unavailable. Check the last successful observation date.
- Keep all relevant data acknowledgments and original dataset licences when sharing or adapting the research.

Sources and setup references:
- NASA Solar Dynamics Observatory: https://sdo.gsfc.nasa.gov/
- Helioviewer: https://helioviewer.org/
- NOAA Space Weather Prediction Center: https://www.swpc.noaa.gov/
- SILSO, Royal Observatory of Belgium: https://www.sidc.be/SILSO/
- Heliophysics Event Knowledgebase: https://www.lmsal.com/hek/
- MongoDB Atlas connection: https://www.mongodb.com/docs/atlas/connect-to-database-deployment/
- Database restore: https://www.mongodb.com/docs/database-tools/mongorestore/
- GitHub Actions secrets: https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets
- Render deployment: https://render.com/docs/your-first-deploy
- Render outbound IPs: https://render.com/docs/outbound-ip-addresses
