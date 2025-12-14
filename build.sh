#!/bin/bash
echo "Installing Python dependencies..."
pip install -r requirements.txt

# Install system dependencies for Pillow
apt-get update
apt-get install -y libjpeg-dev zlib1g-dev
