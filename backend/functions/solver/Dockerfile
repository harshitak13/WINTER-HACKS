# Build context is backend/ (see SolverFunction in template.yaml).
FROM public.ecr.aws/lambda/python:3.12
COPY functions/solver/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Container functions cannot use Lambda layers, so the shared package is copied in.
COPY layers/common/kb ${LAMBDA_TASK_ROOT}/kb
COPY functions/solver/ ${LAMBDA_TASK_ROOT}/solver/
CMD ["solver.app.lambda_handler"]
