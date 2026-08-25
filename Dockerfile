# Use official Playwright Python image based on Ubuntu Jammy
FROM mcr.microsoft.com/playwright/python:v1.40.0-jammy

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HEADLESS=true \
    CHROME_CHANNEL=chromium

# Set working directory
WORKDIR /app

# Install Python requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    playwright install chromium --with-deps

# Copy application source code
COPY . .

# Ensure data and logs directories exist
RUN mkdir -p data/profiles data/chrome-profile logs/screenshots

# Start Telegram Bot
CMD ["python", "bot.py"]
