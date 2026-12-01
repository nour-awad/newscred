# Container image for the NewsCred web app (Hugging Face Spaces, or any Docker host).
# The LLM key is passed at runtime as an environment variable / Space secret, never baked into the image.
FROM python:3.12-slim

RUN useradd -m -u 1000 app
WORKDIR /home/app/newscred

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=app:app . .
USER app

ENV PYTHONPATH=src \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=7860 \
    LLM_PROVIDER=gemini \
    LLM_TEMPERATURE=0.2

EXPOSE 7860
CMD ["python", "-m", "newscred", "serve"]
