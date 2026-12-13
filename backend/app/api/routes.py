import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, File, UploadFile
from pydantic import BaseModel, HttpUrl

from backend.app.services.github_service import connect_github_repository
from backend.app.services.upload_service import (
    EXTRACT_DIR,
    extract_repository_zip,
    save_repository_zip,
)

router = APIRouter()


class GitHubRepositoryRequest(BaseModel):
    repository_url: HttpUrl


_SHOPFLOW_FILES: dict[str, str] = {
    "backend/main.py": '''from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="ShopFlow API")


class ProductOut(BaseModel):
    id: str
    title: str
    price_cents: int
    currency: str


@app.get("/api/products", response_model=list[ProductOut])
def list_products() -> list[ProductOut]:
    return [
        ProductOut(id="prod_1", title="Ceramic Pour-Over Kettle", price_cents=4800, currency="USD"),
        ProductOut(id="prod_2", title="Linseed Cutting Board", price_cents=3200, currency="USD"),
    ]
''',
    "frontend/src/types/product.ts": '''export interface Product {
  id: string;
  name: string;
  price: string;
  rating?: number;
}
''',
    "frontend/src/api/products.ts": '''import type { Product } from "../types/product";

export async function fetchProducts(): Promise<Product[]> {
  const res = await fetch("/api/products");
  if (!res.ok) {
    throw new Error("Failed to load products");
  }
  return res.json();
}
''',
}


def _create_shopflow_sample() -> dict:
    sample_id = str(uuid.uuid4())
    EXTRACT_DIR.mkdir(parents=True, exist_ok=True)
    repo_dir = EXTRACT_DIR / sample_id

    try:
        repo_dir.mkdir(parents=True, exist_ok=False)
        total_bytes = 0
        file_count = 0

        for rel_path, content in _SHOPFLOW_FILES.items():
            target = repo_dir / Path(rel_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            encoded = content.encode("utf-8")
            target.write_bytes(encoded)
            total_bytes += len(encoded)
            file_count += 1

        return {
            "upload_id": sample_id,
            "repository_id": sample_id,
            "name": "shopflow-demo",
            "source_type": "sample",
            "extraction_path": str(repo_dir),
            "files_extracted": file_count,
            "bytes_extracted": total_bytes,
            "status": "extracted",
        }
    except Exception:
        if repo_dir.exists():
            shutil.rmtree(repo_dir, ignore_errors=True)
        raise


_PULSEPAY_FILES: dict[str, str] = {
    "backend/main.py": '''from typing import Any
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="PulsePay Bookings API")


class BookingOut(BaseModel):
    booking_id: str
    slot_label: str
    fee_minor_units: int
    raw_gateway_meta: dict[str, Any]


@app.get("/api/bookings", response_model=list[BookingOut])
def list_bookings() -> list[BookingOut]:
    return [
        BookingOut(
            booking_id="bk_101",
            slot_label="10:00 AM IST",
            fee_minor_units=2500,
            raw_gateway_meta={"settlement_mode": "dynamic_split_v2"},
        )
    ]
''',
    "frontend/src/types/reservation.ts": '''export interface Reservation {
  id: string;
  timeSlot: string;
  amount: string;
  customPolicy?: Record<string, unknown>;
}
''',
    "frontend/src/api/reservations.ts": '''import type { Reservation } from "../types/reservation";

export async function fetchReservations(): Promise<Reservation[]> {
  const res = await fetch("/api/v1/reservations");
  if (!res.ok) {
    throw new Error("Failed to load reservations");
  }
  return res.json();
}
''',
}


def _create_pulsepay_sample() -> dict:
    sample_id = str(uuid.uuid4())
    EXTRACT_DIR.mkdir(parents=True, exist_ok=True)
    repo_dir = EXTRACT_DIR / sample_id

    try:
        repo_dir.mkdir(parents=True, exist_ok=False)
        total_bytes = 0
        file_count = 0

        for rel_path, content in _PULSEPAY_FILES.items():
            target = repo_dir / Path(rel_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            encoded = content.encode("utf-8")
            target.write_bytes(encoded)
            total_bytes += len(encoded)
            file_count += 1

        return {
            "upload_id": sample_id,
            "repository_id": sample_id,
            "name": "pulsepay-demo",
            "source_type": "sample",
            "extraction_path": str(repo_dir),
            "files_extracted": file_count,
            "bytes_extracted": total_bytes,
            "status": "extracted",
            "unfixable_note": "Dynamic raw_gateway_meta vs customPolicy has no safe automatic patch: needs a person, nothing changed.",
        }
    except Exception:
        if repo_dir.exists():
            shutil.rmtree(repo_dir, ignore_errors=True)
        raise


@router.post("/repositories/sample/pulsepay")
def load_pulsepay_sample():
    return _create_pulsepay_sample()


@router.post("/repositories/sample/shopflow")
def load_shopflow_sample():
    return _create_shopflow_sample()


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
