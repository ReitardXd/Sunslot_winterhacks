# Build context is the REPO ROOT (see infra/template.yaml DockerContext).
FROM public.ecr.aws/lambda/python:3.12

COPY backend/requirements-lambda.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements-lambda.txt

COPY backend/common ${LAMBDA_TASK_ROOT}/common
COPY backend/shadow ${LAMBDA_TASK_ROOT}/shadow
COPY backend/scheduler ${LAMBDA_TASK_ROOT}/scheduler
COPY backend/app ${LAMBDA_TASK_ROOT}/app
COPY data/buildings.geojson data/spots.json data/households.json data/forecast-snapshot.json ${LAMBDA_TASK_ROOT}/data/

ENV SUNSLOT_DATA=${LAMBDA_TASK_ROOT}/data
CMD ["app.main.handler"]
