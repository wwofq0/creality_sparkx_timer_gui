FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY sparkx.py .
COPY app.py index.html .
ENV PYTHONUNBUFFERED=1 TZ=Europe/Budapest
EXPOSE 8080
CMD ["python", "/app/app.py"]
