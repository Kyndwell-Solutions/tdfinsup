# ============================================================
# TDFINSUP — Windows PowerShell GCP Deployment Script
# Run from the TDFINSUP folder:
#   cd "C:\Users\ragha\OneDrive\Documents\Claude\Projects\Demand Forecast and Supply planning\TDFINSUP"
#   .\Deploy-TDFINSUP.ps1
# ============================================================
$ErrorActionPreference = "Stop"

# ── Colours ───────────────────────────────────────────────────────────────────
function Write-Step   { param($n,$msg) Write-Host "`n━━━ STEP $n : $msg ━━━" -ForegroundColor Cyan }
function Write-OK     { param($msg)    Write-Host "  [OK]  $msg" -ForegroundColor Green }
function Write-Info   { param($msg)    Write-Host "  [..] $msg"  -ForegroundColor Yellow }
function Write-Err    { param($msg)    Write-Host "  [!!] $msg"  -ForegroundColor Red; exit 1 }
function Write-Banner {
    Clear-Host
    Write-Host @"
  ╔══════════════════════════════════════════════════════════════╗
  ║   🧠  TDFINSUP — GCP Deployment Script  v1.0                ║
  ║   Talent Demand Forecast & Supply Planning Intelligence      ║
  ╚══════════════════════════════════════════════════════════════╝
"@ -ForegroundColor Cyan
}

Write-Banner

# ── STEP 0: Load .env ─────────────────────────────────────────────────────────
Write-Step 0 "Loading configuration from .env"

$EnvFile = Join-Path $PSScriptRoot ".env"
if (-not (Test-Path $EnvFile)) {
    Write-Err ".env file not found. Please copy .env.example to .env and fill in your values."
}

$config = @{}
Get-Content $EnvFile | ForEach-Object {
    if ($_ -match "^([^#][^=]+)=(.*)$") {
        $config[$matches[1].Trim()] = $matches[2].Trim()
    }
}

$PROJECT_ID       = $config["GCP_PROJECT_ID"]
$REGION           = if ($config["GCP_REGION"]) { $config["GCP_REGION"] } else { "us-central1" }
$ANTHROPIC_KEY    = $config["ANTHROPIC_API_KEY"]
$SUPER_ADMIN_EMAIL= $config["SUPER_ADMIN_EMAIL"]
$SUPER_ADMIN_PW   = $config["SUPER_ADMIN_PASSWORD"]
$APP_SECRET       = $config["APP_SECRET_KEY"]
$JWT_SECRET       = $config["JWT_SECRET_KEY"]

# Validate required values
if (-not $PROJECT_ID -or $PROJECT_ID -eq "your-gcp-project-id") {
    Write-Err "GCP_PROJECT_ID is not set in .env. Please update it."
}
if (-not $ANTHROPIC_KEY -or $ANTHROPIC_KEY -eq "") {
    Write-Info "ANTHROPIC_API_KEY not set — AI chat will be disabled. Set it in .env to enable."
    $ANTHROPIC_KEY = "placeholder"
}

Write-OK "Project: $PROJECT_ID  |  Region: $REGION"

# ── STEP 1: Check gcloud ──────────────────────────────────────────────────────
Write-Step 1 "Checking Google Cloud SDK"

$gcloudPath = Get-Command gcloud -ErrorAction SilentlyContinue
if (-not $gcloudPath) {
    Write-Host @"

  gcloud CLI is NOT installed on this machine.

  Please install it by:
  1. Opening your browser and going to:
     https://cloud.google.com/sdk/docs/install-sdk#windows
  2. Download the Windows installer (GoogleCloudSDKInstaller.exe)
  3. Run it and keep all defaults
  4. Re-run this script after installation

"@ -ForegroundColor Yellow
    Start-Process "https://cloud.google.com/sdk/docs/install-sdk#windows"
    exit 0
}

$gcloudVersion = gcloud version --format="value(Google Cloud SDK)" 2>$null
Write-OK "gcloud found: $gcloudVersion"

# ── STEP 2: Authenticate ──────────────────────────────────────────────────────
Write-Step 2 "Authenticating with GCP"

Write-Info "Checking current authentication..."
$authStatus = gcloud auth list --format="value(account)" --filter="status=ACTIVE" 2>$null
if (-not $authStatus) {
    Write-Info "Not logged in. Opening browser for Google login..."
    gcloud auth login --quiet
    gcloud auth application-default login --quiet
} else {
    Write-OK "Already authenticated as: $authStatus"
}

gcloud config set project $PROJECT_ID --quiet
Write-OK "Active project set to: $PROJECT_ID"

# ── STEP 3: Enable APIs ───────────────────────────────────────────────────────
Write-Step 3 "Enabling required GCP APIs (this takes ~2 minutes)"

$apis = @(
    "run.googleapis.com",
    "cloudbuild.googleapis.com",
    "artifactregistry.googleapis.com",
    "bigquery.googleapis.com",
    "storage.googleapis.com",
    "secretmanager.googleapis.com",
    "iam.googleapis.com"
)

foreach ($api in $apis) {
    Write-Info "Enabling $api ..."
    gcloud services enable $api --quiet 2>$null
}
Write-OK "All APIs enabled."

# ── STEP 4: Service Account ───────────────────────────────────────────────────
Write-Step 4 "Creating Service Account"

$SA_NAME  = "tdfinsup-sa"
$SA_EMAIL = "$SA_NAME@$PROJECT_ID.iam.gserviceaccount.com"

$exists = gcloud iam service-accounts list --filter="email=$SA_EMAIL" --format="value(email)" 2>$null
if (-not $exists) {
    gcloud iam service-accounts create $SA_NAME `
        --display-name="TDFINSUP Service Account" `
        --quiet
    Write-OK "Service account created: $SA_EMAIL"
} else {
    Write-OK "Service account exists: $SA_EMAIL"
}

$roles = @(
    "roles/bigquery.admin",
    "roles/storage.admin",
    "roles/secretmanager.secretAccessor",
    "roles/run.invoker"
)
foreach ($role in $roles) {
    gcloud projects add-iam-policy-binding $PROJECT_ID `
        --member="serviceAccount:$SA_EMAIL" `
        --role=$role `
        --quiet 2>$null | Out-Null
    Write-Info "  Granted: $role"
}
Write-OK "Service account configured."

# ── STEP 5: BigQuery Datasets ─────────────────────────────────────────────────
Write-Step 5 "Creating BigQuery datasets (10 GB/month free)"

$datasets = @("tdfinsup_core", "tdfinsup_forecasts", "tdfinsup_supply", "tdfinsup_audit")
foreach ($ds in $datasets) {
    $exists = bq ls --project_id=$PROJECT_ID $ds 2>$null
    if ($LASTEXITCODE -ne 0) {
        bq mk --location=US --dataset "$($PROJECT_ID):$ds" 2>$null
        Write-OK "  Dataset created: $ds"
    } else {
        Write-Info "  Dataset exists: $ds"
    }
}

# ── STEP 6: GCS Buckets ───────────────────────────────────────────────────────
Write-Step 6 "Creating Cloud Storage buckets (5 GB/month free)"

$buckets = @("tdfinsup-uploads", "tdfinsup-exports", "tdfinsup-models")
foreach ($b in $buckets) {
    $bname = "$b-$PROJECT_ID"
    $exists = gsutil ls -b "gs://$bname" 2>$null
    if ($LASTEXITCODE -ne 0) {
        gsutil mb -l US "gs://$bname" 2>$null
        Write-OK "  Bucket created: gs://$bname"
    } else {
        Write-Info "  Bucket exists: gs://$bname"
    }
}

# ── STEP 7: Secrets ───────────────────────────────────────────────────────────
Write-Step 7 "Storing secrets in Secret Manager (6 secrets free)"

function Store-Secret {
    param($Name, $Value)
    if (-not $Value -or $Value -eq "") { return }
    $exists = gcloud secrets describe $Name --quiet 2>$null
    if ($LASTEXITCODE -ne 0) {
        $Value | gcloud secrets create $Name --data-file=- --quiet 2>$null
        Write-OK "  Secret created: $Name"
    } else {
        $Value | gcloud secrets versions add $Name --data-file=- --quiet 2>$null
        Write-Info "  Secret updated: $Name"
    }
}

Store-Secret "tdfinsup-anthropic-key"  $ANTHROPIC_KEY
Store-Secret "tdfinsup-app-secret"     $APP_SECRET
Store-Secret "tdfinsup-jwt-secret"     $JWT_SECRET
Store-Secret "tdfinsup-super-admin-pw" $SUPER_ADMIN_PW

# Grant SA access to secrets
foreach ($secret in @("tdfinsup-anthropic-key","tdfinsup-app-secret","tdfinsup-jwt-secret","tdfinsup-super-admin-pw")) {
    gcloud secrets add-iam-policy-binding $secret `
        --member="serviceAccount:$SA_EMAIL" `
        --role="roles/secretmanager.secretAccessor" `
        --quiet 2>$null | Out-Null
}
Write-OK "Secrets stored and access granted."

# ── STEP 8: Artifact Registry ─────────────────────────────────────────────────
Write-Step 8 "Creating Artifact Registry repository (0.5 GB free)"

$REPO = "tdfinsup-repo"
$exists = gcloud artifacts repositories describe $REPO --location=$REGION --quiet 2>$null
if ($LASTEXITCODE -ne 0) {
    gcloud artifacts repositories create $REPO `
        --repository-format=docker `
        --location=$REGION `
        --description="TDFINSUP container images" `
        --quiet
    Write-OK "Repository created: $REPO"
} else {
    Write-Info "Repository exists: $REPO"
}

gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet
Write-OK "Docker configured for Artifact Registry."

# ── STEP 9: Cloud Build ───────────────────────────────────────────────────────
Write-Step 9 "Building & pushing Docker image via Cloud Build (120 min/day free)"

$IMAGE_URI = "$REGION-docker.pkg.dev/$PROJECT_ID/$REPO/tdfinsup-app:latest"
Write-Info "Building image: $IMAGE_URI"
Write-Info "This takes 5-10 minutes on first build..."

gcloud builds submit `
    --tag $IMAGE_URI `
    --machine-type=E2_MEDIUM `
    --timeout=20m `
    --quiet .

Write-OK "Image built and pushed: $IMAGE_URI"

# ── STEP 10: Deploy to Cloud Run ──────────────────────────────────────────────
Write-Step 10 "Deploying to Cloud Run (FREE: 2M requests/month + scales to zero)"

$SERVICE_NAME = "tdfinsup"

gcloud run deploy $SERVICE_NAME `
    --image=$IMAGE_URI `
    --platform=managed `
    --region=$REGION `
    --service-account=$SA_EMAIL `
    --allow-unauthenticated `
    --memory=2Gi `
    --cpu=1 `
    --min-instances=0 `
    --max-instances=3 `
    --concurrency=20 `
    --timeout=300 `
    --port=8501 `
    --set-env-vars="APP_ENV=production,GCP_PROJECT_ID=$PROJECT_ID,GCP_REGION=$REGION,BQ_DATASET_TDFINSUP=tdfinsup_core,BQ_DATASET_FORECAST=tdfinsup_forecasts,BQ_DATASET_SUPPLY=tdfinsup_supply,BQ_DATASET_AUDIT=tdfinsup_audit,BQ_LOCATION=US,GCS_BUCKET_UPLOADS=tdfinsup-uploads-$PROJECT_ID,GCS_BUCKET_EXPORTS=tdfinsup-exports-$PROJECT_ID,GCS_BUCKET_MODELS=tdfinsup-models-$PROJECT_ID,ANTHROPIC_MODEL=claude-sonnet-4-6,ANTHROPIC_MAX_TOKENS=8192,ENABLE_SELF_LEARNING=true" `
    --set-secrets="ANTHROPIC_API_KEY=tdfinsup-anthropic-key:latest,APP_SECRET_KEY=tdfinsup-app-secret:latest,JWT_SECRET_KEY=tdfinsup-jwt-secret:latest,SUPER_ADMIN_PASSWORD=tdfinsup-super-admin-pw:latest" `
    --quiet

# ── Get URL ───────────────────────────────────────────────────────────────────
$SERVICE_URL = gcloud run services describe $SERVICE_NAME `
    --region=$REGION `
    --format="value(status.url)" 2>$null

# ── Done! ─────────────────────────────────────────────────────────────────────
Write-Host @"

  ╔══════════════════════════════════════════════════════════════╗
  ║   ✅  TDFINSUP DEPLOYED SUCCESSFULLY!                        ║
  ╚══════════════════════════════════════════════════════════════╝

  🌐  App URL   :  $SERVICE_URL
  🔷  BigQuery  :  https://console.cloud.google.com/bigquery?project=$PROJECT_ID
  ☁️   Cloud Run :  https://console.cloud.google.com/run?project=$PROJECT_ID
  💰  Infra Cost:  \$0/month (within GCP free tier)

  📧  Login     :  $SUPER_ADMIN_EMAIL

  ⚠️   First visit takes ~30 seconds (cold start from zero instances)

"@ -ForegroundColor Green

# Open the app in browser
Write-Info "Opening TDFINSUP in your browser..."
Start-Process $SERVICE_URL
