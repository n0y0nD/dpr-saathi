# Public demo image. Locally:  docker build -t dpr-saathi . && docker run -p 8090:8090 dpr-saathi
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 user
USER user
WORKDIR /home/user/app
COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt
COPY --chown=user app app
COPY --chown=user engine engine
COPY --chown=user rules rules
COPY --chown=user tests tests
ENV DPR_PUBLIC=1 DPR_HOST=0.0.0.0 PORT=8090 PYTHONUNBUFFERED=1
EXPOSE 8090
CMD ["python", "-m", "app.main"]
