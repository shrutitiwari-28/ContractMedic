from fastapi import APIRouter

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