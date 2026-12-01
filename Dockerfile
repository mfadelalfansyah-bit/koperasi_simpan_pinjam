FROM python:3.11-slim

WORKDIR /app

# Install dependensi Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Salin seluruh kode aplikasi
COPY . .

# Pastikan folder instance dapat ditulis (HF Spaces memakai non-root user)
RUN mkdir -p /app/instance && chmod -R 777 /app/instance

EXPOSE 7860

CMD ["sh", "-c", "flask db upgrade && gunicorn \"app:create_app()\" --bind 0.0.0.0:7860 --workers 2 --threads 4"]
