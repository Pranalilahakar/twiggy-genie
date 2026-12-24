
import hashlib

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User


# Read the Bearer token from the Authorization header
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db)
):
    # Reject requests without a Bearer token
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is required",
            headers={"WWW-Authenticate": "Bearer"}
        )

    # Get the original token from the request
    token = credentials.credentials

    # Convert token into SHA-256 hash
    token_hash = hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()

    # Find the user with the matching token hash
    user = db.query(User).filter(
        User.token_hash == token_hash,
        User.is_active.is_(True)
    ).first()

    # Reject invalid or inactive users
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or inactive authentication token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    # Return the authenticated user
    return user
