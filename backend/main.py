from fastapi import FastAPI

app = FastAPI(
    title="CyberSOC AI API",
    version="0.1.0"
)


@app.get("/")
def root():
    return {
        "project": "Intelligent Cybersecurity SOC Assistant",
        "status": "running"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy"
    }