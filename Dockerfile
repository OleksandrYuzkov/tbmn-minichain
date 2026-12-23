FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY minichain ./minichain
RUN useradd -m node && mkdir /app/data && chown node /app/data
USER node
ENV PYTHONIOENCODING=utf-8
EXPOSE 5000
ENTRYPOINT ["python", "-m", "minichain.node", "--host", "0.0.0.0", "--port", "5000"]
