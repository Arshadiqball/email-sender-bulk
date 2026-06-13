#!/bin/bash
# Quick start script for Email Sender (Web Version)

echo "Starting Email Sender Web Application..."
echo ""

# Activate virtual environment if it exists
if [ -d "venv" ]; then
    source venv/bin/activate
fi

echo "Open your browser and go to: http://localhost:5000"
echo "Press Ctrl+C to stop the server"
echo ""

python3 app.py

