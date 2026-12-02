# API de la app móvil (api/principal.py) para Google Cloud Run. Solo lleva api/ y algoritmo/: nada de excels,
# imágenes, procesador ni secretos (la configuración llega por variables de entorno: SUPABASE_URL,
# SUPABASE_CLAVE_SERVICIO, R2_URL_PUBLICA, ORS_API_KEY). Cloud Run da el puerto en $PORT.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DETRAS_DE_PROXY=1

WORKDIR /app
COPY requirements.txt ./
COPY api/requirements.txt api/
RUN pip install -r api/requirements.txt

COPY algoritmo/ algoritmo/
COPY api/ api/

# sin permisos de administrador dentro del contenedor
RUN useradd --create-home api
USER api

# Una sola instancia y un solo proceso: los límites de peticiones y los mazos de Food match viven en memoria.
CMD ["sh", "-c", "exec uvicorn api.principal:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1"]
