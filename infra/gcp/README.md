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
(`min=1`, `max=2`, 2 vCPU, 2 GiB), points the A2A agent card and CORS at the service URL, and prints it. Add
`https://<service-url>/*` to the Maps browser key's allowed referrers.
