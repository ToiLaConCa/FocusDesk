"""The photo on the student card (CONTRACT C37). It is cut in the browser; here only its size and its kind are checked."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from .auth import get_current_user
from .database import db_session

router = APIRouter(prefix="/api/profile", tags=["photo"])
User = Annotated[dict[str, Any], Depends(get_current_user)]

MAX_BYTES = 300 * 1024
HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}


def _store(user_id: str, image: bytes) -> None:
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO user_photos (user_id, image) VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET image = excluded.image, updated_at = datetime('now')
            """,
            (user_id, image),
        )


@router.get("/photo")
def get_photo(current_user: User) -> Response:
    with db_session() as conn:
        row = conn.execute("SELECT image FROM user_photos WHERE user_id = ?", (current_user["id"],)).fetchone()
    if not row:
        return Response(status_code=204, headers=HEADERS)
    return Response(row["image"], media_type="image/jpeg", headers=HEADERS)


@router.put("/photo")
async def put_photo(request: Request, current_user: User) -> Any:
    image = bytearray()
    async for block in request.stream():
        image += block
        if len(image) > MAX_BYTES:
            return JSONResponse({"detail": "Ảnh nặng quá. Chọn ảnh khác nhé.", "code": "PHOTO_TOO_LARGE"}, 413)
    if not (image.startswith(b"\xff\xd8\xff") and image.endswith(b"\xff\xd9")):
        return JSONResponse({"detail": "Tệp này không phải ảnh JPEG.", "code": "BAD_PHOTO"}, 400)
    await run_in_threadpool(_store, current_user["id"], bytes(image))
    return {"ok": True}


@router.delete("/photo")
def delete_photo(current_user: User) -> dict[str, bool]:
    with db_session() as conn:
        conn.execute("DELETE FROM user_photos WHERE user_id = ?", (current_user["id"],))
    return {"ok": True}
