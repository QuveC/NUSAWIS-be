import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import business_rate_limit, get_db, require_roles
from app.models.user import UserRole
from app.schemas.business import BusinessCreate, BusinessOut, MyBusinesses
from app.schemas.user import UserOut
from app.services import business_service

# Sisi User: ajukan usaha & cek status verifikasi. Pengelola/Admin -> 403.
only_user = require_roles(UserRole.USER)

router = APIRouter(
    prefix="/businesses",
    tags=["Usaha"],
    dependencies=[Depends(business_rate_limit)],
)


@router.post(
    "",
    response_model=BusinessOut,
    status_code=status.HTTP_201_CREATED,
    summary="Isi form pendaftaran usaha",
    description=(
        "Pengajuan dibuat dengan status PENDING dan menunggu verifikasi Pengelola. "
        "Satu usaha per user: 409 kalau masih punya usaha PENDING atau APPROVED. "
        "Pengajuan yang ditolak tidak bisa diubah, tapi user boleh mengajukan yang baru. "
        "`category_id` dari `GET /home/categories`."
    ),
)
def submit_business(
    payload: BusinessCreate,
    user: UserOut = Depends(only_user),
    db: Session = Depends(get_db),
):
    return business_service.submit(db, user.id, payload)


@router.get(
    "/me",
    response_model=MyBusinesses,
    summary="Cek status verifikasi: semua pengajuan usaha saya",
    description=(
        "Terbaru dulu. `can_apply = true` berarti tombol/form pendaftaran boleh ditampilkan. "
        "Pengajuan REJECTED menyertakan `reject_reason`."
    ),
)
def list_my_businesses(
    user: UserOut = Depends(only_user),
    db: Session = Depends(get_db),
):
    return business_service.get_mine(db, user.id)


@router.get(
    "/me/{business_id}",
    response_model=BusinessOut,
    summary="Detail satu pengajuan usaha saya",
    description="404 kalau tidak ada atau milik user lain.",
)
def get_my_business(
    business_id: uuid.UUID,
    user: UserOut = Depends(only_user),
    db: Session = Depends(get_db),
):
    return business_service.get_one(db, user.id, business_id)
