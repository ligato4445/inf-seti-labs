from socket import gethostname

from fastapi import FastAPI

app = FastAPI(openapi_url=None)


@app.get("/")
def hello() -> dict[str, str]:
    return {
        "message": "Hello from Docker!",
        "hostname": gethostname(),
    }
