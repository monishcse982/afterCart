from typing import Annotated

from fastapi import Header, HTTPException
from starlette import status


def extract_bearer_token(
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    parts = authorization.split() if authorization else []
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return parts[1]
