from fastapi import APIRouter, File, UploadFile

from app.services.upload_service import save_repository_zip

router = APIRouter()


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