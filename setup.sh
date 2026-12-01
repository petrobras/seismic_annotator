#!/bin/bash

# This script automates the setup and execution of the application as described in step_by_step.md

# Step 1: Create virtual environment
if [ ! -d "my_venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv my_venv
    if [ $? -ne 0 ]; then
        echo "Failed to create virtual environment. Please ensure python3 and venv are installed."
        exit 1
    fi
else
    echo "Virtual environment 'my_venv' already exists."
fi

# Step 2: Activate virtual environment
source my_venv/bin/activate

# Step 3: Install requirements
pip install -r requirements.txt --retries 0
