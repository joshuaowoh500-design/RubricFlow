from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from rubricflow_api import admin, annotator, auth, evaluations, exports, reviews, workspaces
from rubricflow_api.config import settings

app = FastAPI(title="RubricFlow API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(workspaces.router)
app.include_router(exports.router)
app.include_router(annotator.router)
app.include_router(evaluations.annotator_router)
app.include_router(evaluations.admin_router)
app.include_router(reviews.reviewer_router)
app.include_router(reviews.admin_router)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}
