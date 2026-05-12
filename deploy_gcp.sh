#!/bin/bash
# ============================================================
# TDFINSUP — GCP Free-Tier Deployment Script
# Run: bash deploy_gcp.sh
# Requires: gcloud CLI, Docker installed on your machine
# ============================================================
set -euo pipefail

# ── CONFIGURATION — edit these ────────────────────────────────────────────────
GCP_PROJECT_ID="${GCP_PROJECT_ID:-your-gcp-project-id}"
GCP_REGION="${GCP_REGION:-us-central1}"
SERVICE_NAME="tdfinsup"
IMAGE_NAME="tdfinsup-app"
REPO_NAME="tdfinsup-repo"
SA_NAME="tdfinsup-sa"

# Colours
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
BLUE='\033[0;34m'; CYAN='\033[0;36m'; NC='\033[0m'

info()    { echo -e "${BLUE}[INFO]${NC}  $*"; }
success() { echo -e "${GREEN}[OK]${NC}    $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error()   { echo -e "${RED}[ERROR]${NC} $*"; exit 1; }
step()    { echo -e "\n${CYAN}━━━ STEP $* ${NC}"; }

# ── Pre-flight checks ──────────────────────────────────────────────────────────
step "0: Pre-flight checks"
command -v gcloud >/dev/null 2>&1 || error "gcloud not found. Install: https://cloud.google.com/sdk/docs/install"
command -v docker  >/dev/null 2>&1 || error "docker not found. Install: https://docs.docker.com/get-docker/"
[ -f ".env" ]            || error ".env file not found. Copy .env.example to .env and fill it in."
[ -f "app.py" ]          || error "app.py not found. Run this script from the TDFINSUP directory."
success "All pre-flight checks passed."

# ── Authenticate & set project ─────────────────────────────────────────────────
step "1: Authenticate & configure GCP project"
gcloud config set project "$GCP_PROJECT_ID"
gcloud auth configure-docker "${GCP_REGION}-docker.pkg.dev" --quiet
success "Configured project: $GCP_PROJECT_ID"

# ── Enable required APIs ───────────────────────────────────────────────────────
step "2: Enable GCP APIs (free)"
APIS=(
  "run.googleapis.com"
  "cloudbuild.googleapis.com"
  "artifactregistry.googleapis.com"
  "bigquery.googleapis.com"
  "storage.googleapis.com"
  "secretmanager.googleapis.com"
  "iam.googleapis.com"
)
for api in "${APIS[@]}"; do
  info "Enabling $api..."
  gcloud services enable "$api" --quiet
done
success "All APIs enabled."

# ── Create Artifact Registry repository ───────────────────────────────────────
step "3: Create Artifact Registry (0.5 GB free)"
if ! gcloud artifacts repositories describe "$REPO_NAME" \
     --location="$GCP_REGION" --quiet 2>/dev/null; then
  gcloud artifacts repositories create "$REPO_NAME" \
    --repository-format=docker \
    --location="$GCP_REGION" \
    --description="TDFINSUP Docker images" \
    --quiet
  success "Repository created: $REPO_NAME"
else
  info "Repository already exists: $REPO_NAME"
fi

# ── Create Service Account ─────────────────────────────────────────────────────
step "4: Create & configure Service Account"
SA_EMAIL="${SA_NAME}@${GCP_PROJECT_ID}.iam.gserviceaccount.com"
if ! gcloud iam service-accounts describe "$SA_EMAIL" --quiet 2>/dev/null; then
  gcloud iam service-accounts create "$SA_NAME" \
    --display-name="TDFINSUP Service Account" \
    --quiet
  success "Service account created: $SA_EMAIL"
else
  info "Service account exists: $SA_EMAIL"
fi

# Grant required roles
ROLES=(
  "roles/bigquery.admin"
  "roles/storage.admin"
  "roles/secretmanager.secretAccessor"
  "roles/run.invoker"
)
for role in "${ROLES[@]}"; do
  gcloud projects add-iam-policy-binding "$GCP_PROJECT_ID" \
    --member="serviceAccount:${SA_EMAIL}" \
    --role="$role" \
    --quiet >/dev/null
  info "Granted: $role"
done
success "Service account configured."

# ── Create BigQuery datasets ───────────────────────────────────────────────────
step "5: Create BigQuery datasets (10 GB/mo free)"
DATASETS=("tdfinsup_core" "tdfinsup_forecasts" "tdfinsup_supply" "tdfinsup_audit")
for ds in "${DATASETS[@]}"; do
  if ! bq ls --project_id="$GCP_PROJECT_ID" "$ds" >/dev/null 2>&1; then
    bq mk --location=US --dataset "${GCP_PROJECT_ID}:${ds}"
    success "Dataset created: $ds"
  else
    info "Dataset exists: $ds"
  fi
done

# ── Create GCS buckets ─────────────────────────────────────────────────────────
step "6: Create Cloud Storage buckets (5 GB/mo free)"
BUCKETS=("tdfinsup-uploads-${GCP_PROJECT_ID}" "tdfinsup-exports-${GCP_PROJECT_ID}" "tdfinsup-ml-models-${GCP_PROJECT_ID}")
for bucket in "${BUCKETS[@]}"; do
  if ! gsutil ls -b "gs://${bucket}" >/dev/null 2>&1; then
    gsutil mb -l US "gs://${bucket}"
    gsutil lifecycle set <(echo '{"rule":[{"action":{"type":"Delete"},"condition":{"age":90}}]}') "gs://${bucket}"
    success "Bucket created: gs://$bucket (90-day auto-delete)"
  else
    info "Bucket exists: gs://$bucket"
  fi
done

# ── Store secrets in Secret Manager ───────────────────────────────────────────
step "7: Store secrets in Secret Manager (6 secrets free)"
store_secret() {
  local name="$1" value="$2"
  if ! gcloud secrets describe "$name" --quiet 2>/dev/null; then
    echo -n "$value" | gcloud secrets create "$name" --data-file=- --quiet
    success "Secret created: $name"
  else
    echo -n "$value" | gcloud secrets versions add "$name" --data-file=- --quiet
    info "Secret updated: $name"
  fi
}

# Read from .env
source_env() { grep "^$1=" .env 2>/dev/null | cut -d= -f2- || echo ""; }

ANTHROPIC_KEY="$(source_env ANTHROPIC_API_KEY)"
APP_SECRET="$(source_env APP_SECRET_KEY)"
JWT_SECRET="$(source_env JWT_SECRET_KEY)"
SUPER_PW="$(source_env SUPER_ADMIN_PASSWORD)"

[ -n "$ANTHROPIC_KEY" ] && store_secret "tdfinsup-anthropic-key"  "$ANTHROPIC_KEY"
[ -n "$APP_SECRET"    ] && store_secret "tdfinsup-app-secret"     "$APP_SECRET"
[ -n "$JWT_SECRET"    ] && store_secret "tdfinsup-jwt-secret"     "$JWT_SECRET"
[ -n "$SUPER_PW"      ] && store_secret "tdfinsup-super-admin-pw" "$SUPER_PW"

# Grant Cloud Run SA access to secrets
gcloud secrets add-iam-policy-binding tdfinsup-anthropic-key \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="roles/secretmanager.secretAccessor" --quiet 2>/dev/null || true

# ── Build Docker image ─────────────────────────────────────────────────────────
step "8: Build & push Docker image (Cloud Build — 120 min/day free)"
IMAGE_URI="${GCP_REGION}-docker.pkg.dev/${GCP_PROJECT_ID}/${REPO_NAME}/${IMAGE_NAME}:latest"
info "Building: $IMAGE_URI"
gcloud builds submit \
  --tag "$IMAGE_URI" \
  --machine-type=E2_MEDIUM \
  --timeout=20m \
  --quiet .
success "Image pushed: $IMAGE_URI"

# ── Deploy to Cloud Run ────────────────────────────────────────────────────────
step "9: Deploy to Cloud Run (FREE: 2M req/mo + 360K GB-sec)"
gcloud run deploy "$SERVICE_NAME" \
  --image="$IMAGE_URI" \
  --platform=managed \
  --region="$GCP_REGION" \
  --service-account="$SA_EMAIL" \
  --allow-unauthenticated \
  --memory=2Gi \
  --cpu=1 \
  --min-instances=0 \
  --max-instances=3 \
  --concurrency=20 \
  --timeout=300 \
  --port=8501 \
  --set-env-vars="\
APP_ENV=production,\
GCP_PROJECT_ID=${GCP_PROJECT_ID},\
GCP_REGION=${GCP_REGION},\
BQ_DATASET_TDFINSUP=tdfinsup_core,\
BQ_DATASET_FORECAST=tdfinsup_forecasts,\
BQ_DATASET_SUPPLY=tdfinsup_supply,\
BQ_DATASET_AUDIT=tdfinsup_audit,\
BQ_LOCATION=US,\
GCS_BUCKET_UPLOADS=tdfinsup-uploads-${GCP_PROJECT_ID},\
GCS_BUCKET_EXPORTS=tdfinsup-exports-${GCP_PROJECT_ID},\
GCS_BUCKET_MODELS=tdfinsup-ml-models-${GCP_PROJECT_ID},\
ANTHROPIC_MODEL=claude-sonnet-4-6,\
ANTHROPIC_MAX_TOKENS=8192,\
ENABLE_SELF_LEARNING=true" \
  --set-secrets="\
ANTHROPIC_API_KEY=tdfinsup-anthropic-key:latest,\
APP_SECRET_KEY=tdfinsup-app-secret:latest,\
JWT_SECRET_KEY=tdfinsup-jwt-secret:latest,\
SUPER_ADMIN_PASSWORD=tdfinsup-super-admin-pw:latest" \
  --quiet

# ── Print results ──────────────────────────────────────────────────────────────
step "10: Deployment complete!"
SERVICE_URL=$(gcloud run services describe "$SERVICE_NAME" \
  --region="$GCP_REGION" \
  --format='value(status.url)' 2>/dev/null)

echo ""
echo -e "${GREEN}╔══════════════════════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║         🧠 TDFINSUP DEPLOYED SUCCESSFULLY!               ║${NC}"
echo -e "${GREEN}╚══════════════════════════════════════════════════════════╝${NC}"
echo ""
echo -e "  🌐 URL:         ${CYAN}${SERVICE_URL}${NC}"
echo -e "  🔷 BigQuery:    ${CYAN}https://console.cloud.google.com/bigquery?project=${GCP_PROJECT_ID}${NC}"
echo -e "  ☁️  Cloud Run:   ${CYAN}https://console.cloud.google.com/run?project=${GCP_PROJECT_ID}${NC}"
echo -e "  💰 Cost:        ${GREEN}\$0/month (within free tier limits)${NC}"
echo ""
echo -e "  📧 Login:       ${CYAN}$(source_env SUPER_ADMIN_EMAIL)${NC}"
echo ""
warn "First visit may take ~30s (cold start from zero instances)"
warn "Redis/Celery is disabled — session state uses Streamlit memory instead"
