#!/bin/bash
# scripts/setup_local.sh (Optimized)
# Sets up a lightweight local environment for deployment and monitoring.

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

# Create requirements_deploy.txt if it doesn't exist
cat <<EOF > requirements_deploy.txt
paramiko>=3.4.0
pyyaml>=6.0
requests>=2.31.0
EOF

echo "🐍 Creating virtual environment (venv)..."
python3 -m venv venv

echo "📦 Installing deployment tools..."
./venv/bin/pip install -r requirements_deploy.txt

echo "🔑 Setting execution permissions..."
chmod +x scripts/manage.sh
chmod +x scripts/deploy.py

echo "✅ Setup complete!"
echo "🚀 To deploy, run: ./venv/bin/python scripts/deploy.py"
