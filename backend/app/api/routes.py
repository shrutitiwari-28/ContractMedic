from fastapi import APIRouter, File, UploadFile

from app.services.upload_service import save_repository_zip, extract_repository_zip

from pydantic import BaseModel, HttpUrl

from app.services.github_service import connect_github_repository

router = APIRouter()
class GitHubRepositoryRequest(BaseModel):
    repository_url: HttpUrl


@router.post("/repositories/github")
def connect_github(request: GitHubRepositoryRequest):
    return connect_github_repository(str(request.repository_url))


@router.get("/")
def root():
    return {
        "message": "ContractMedic API is running",
        "status": "healthy",
    }


@router.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "ContractMedic Backend",
    }


@router.post("/repositories/upload")
async def upload_repository(file: UploadFile = File(...)):
    return await save_repository_zip(file)

@router.post("/repositories/{upload_id}/extract")
def extract_repository(upload_id: str):
    return extract_repository_zip(upload_id)
