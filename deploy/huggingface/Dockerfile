# Hugging Face Space (Docker). Builds the public demo from the GitHub repository.
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends git libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 user
USER user
WORKDIR /home/user

# a new commit on GitHub changes this file, so the next build fetches the new code
ADD --chown=user https://api.github.com/repos/n0y0nD/dpr-saathi/commits/main /home/user/commit.json
RUN git clone --depth 1 https://github.com/n0y0nD/dpr-saathi.git app
WORKDIR /home/user/app
RUN pip install --no-cache-dir --user -r requirements.txt

ENV DPR_PUBLIC=1 DPR_HOST=0.0.0.0 PORT=7860 PYTHONUNBUFFERED=1
EXPOSE 7860
CMD ["python", "-m", "app.main"]
