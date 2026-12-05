# Deploying Ellanga to Google Cloud

One container on Cloud Run serves the web app, the API, the A2A agent and the MCP server. Gemini runs on Vertex AI
through the runtime service account, so the container holds no Google credentials.

## One-time setup

1. Enable APIs: Cloud Run, Cloud Build, Artifact Registry, Vertex AI, Secret Manager, Firestore, Maps JavaScript,
   Weather, Earth Engine.
2. Create the runtime service account `ellanga-runtime` with `roles/aiplatform.user`, `roles/datastore.user`,
   `roles/secretmanager.secretAccessor`, `roles/logging.logWriter` (and `roles/earthengine.writer` for the pipeline).
3. Create a Firestore database (Native mode) in `asia-south1`.
4. Create the secrets (values are never printed or committed):

   ```bash
   printf '%s' "$KEY" | gcloud secrets create GEMINI_API_KEY --data-file=-          # Decisions API
   printf '%s' "$KEY" | gcloud secrets create GOOGLE_WEATHER_API_KEY --data-file=-  # restricted to Weather API
   printf '%s' "$KEY" | gcloud secrets create GOOGLE_MAPS_BROWSER_KEY --data-file=- # restricted by referrer
   openssl rand -hex 32 | gcloud secrets create EDGE_HMAC_SECRET --data-file=-      # sensor signing
   ```

`setup_wif.sh` additionally configures keyless GitHub Actions deploys (Workload Identity Federation).

## Deploy

```bash
GCP_PROJECT_ID=your-project bash infra/gcp/deploy.sh
```

The script builds with Cloud Build (the image precomputes both scenario plans), deploys one always-warm instance
(`min=1`, `max=1`, 2 vCPU, 2 GiB, so approvals and live sensor readings look the same to every visitor during a demo;
raise `max` for real traffic once records are read from Firestore only), points the A2A agent card and CORS at the
service URL, and prints it. Add `https://<service-url>/*` to the Maps browser key's allowed referrers. The 3D map
(Photorealistic 3D Maps in the Maps JavaScript API) works with the same browser key; no extra API is needed.

## Refreshing the data

`make data` rebuilds the dataset, including the Earth Engine step (project registered for noncommercial use; a full
run takes about 10 minutes and under 10 EECU-hours). Then run `make evals-live` and redeploy.

## Live mode refresh (Cloud Scheduler)

Cloud Run gives a container CPU only while it serves a request, so Live mode rebuilds once at every container start
and whenever someone opens it and it is more than three hours old (a few seconds). Cloud Scheduler also calls the
protected refresh endpoint every three hours, so Live mode is fresh before anyone opens it. The app accepts only
Google-signed OIDC tokens issued to the runtime service account for its own URL (`ELLANGA_SCHEDULER_SA`, set by
`deploy.sh`); any other caller gets 401, and refreshes are at most one every five minutes.

```bash
bash infra/gcp/scheduler.sh            # creates or updates the job ellanga-live-refresh (asia-south1)
gcloud scheduler jobs run ellanga-live-refresh --location=asia-south1   # trigger one refresh now
```

Cost: Cloud Scheduler gives three free jobs per billing account; this is one.
