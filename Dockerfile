FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY . .
RUN mkdir -p /app/work /home/analyst && chown -R 10001:10001 /app/work /home/analyst
ENV HOME=/home/analyst
USER 10001:10001
CMD ["python", "-m", "pipeline", "watch"]
