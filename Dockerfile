# ── TDFINSUP — Dockerfile ────────────────────────────────────────────────────
FROM python:3.11-slim

LABEL maintainer="TDFINSUP Team"
LABEL description="Talent Demand Forecast & Supply Planning Intelligence Engine"

# System deps
RUN apt-get update && apt-get install -y \
    gcc g++ curl git libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create data directories
RUN mkdir -p data/uploads data/exports data/models

# Non-root user for security
RUN useradd -m -u 1000 tdfinsup && chown -R tdfinsup:tdfinsup /app
USER tdfinsup

# Expose Streamlit port
EXPOSE 8501

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8501/_stcore/health || exit 1

# Run Streamlit
CMD ["streamlit", "run", "app.py", \
     "--server.port=8501", \
     "--server.address=0.0.0.0", \
     "--server.headless=true", \
     "--server.enableCORS=false", \
     "--server.enableXsrfProtection=true", \
     "--browser.gatherUsageStats=false"]
