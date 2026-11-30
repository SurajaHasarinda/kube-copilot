from fastapi import APIRouter, HTTPException, Request, status

from config.auth import create_access_token
from config.rate_limit import limiter
from config.schemas import TokenRequest, TokenResponse
from config.settings import JWT_ACCESS_TOKEN_EXPIRE_MINUTES, LOGIN_RATE_LIMIT
from services import login_guard
from services.auth_service import auth_service

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


@router.post("/token", response_model=TokenResponse)
@limiter.limit(LOGIN_RATE_LIMIT)
async def get_token(request: Request, body: TokenRequest):
    """
    Authenticate with username and password and receive a JWT bearer token.
    Use this token in the `Authorization: Bearer <token>` header for all
    subsequent requests.
    """
    username = body.username

    remaining = login_guard.is_locked(username)
    if remaining:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Try again later.",
            headers={"Retry-After": str(remaining)},
        )

    if not auth_service.authenticate_user(username, body.password):
        login_guard.record_failure(username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    login_guard.reset(username)
    token = create_access_token(
        data={"sub": username, "type": "access"}
    )
    return TokenResponse(
        access_token=token,
        expires_in_minutes=JWT_ACCESS_TOKEN_EXPIRE_MINUTES,
    )


from fastapi import Depends
from config.auth import verify_jwt_token, get_current_user
from config.schemas import ChangePasswordRequest, ChangeUsernameRequest, ChangeEmailRequest, UserInfoResponse, ChangeNotificationsRequest
 
@router.get("/me", response_model=UserInfoResponse)
async def read_users_me(current_user: dict = Depends(get_current_user)):
    """
    Get the current authenticated user's information.
    """
    return UserInfoResponse(**current_user)


@router.post("/change-password")
async def change_password(
    request: ChangePasswordRequest,
    token_payload: dict = Depends(verify_jwt_token)
):
    """
    Change the password for the currently authenticated user.
    """
    username = token_payload.get("sub")
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload.",
        )
        
    success = auth_service.change_password(
        username, request.current_password, request.new_password
    )
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid current password.",
        )
        
    return {"message": "Password updated successfully."}


@router.post("/change-username")
async def change_username(
    request: ChangeUsernameRequest,
    token_payload: dict = Depends(verify_jwt_token)
):
    """
    Change the username for the currently authenticated user.
    Returns a new token with the updated username.
    """
    old_username = token_payload.get("sub")
    if not old_username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload.",
        )
    
    success = auth_service.change_username(
        old_username, request.new_username, request.password
    )
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid password or username already exists.",
        )
    
    # Generate new token with updated username
    new_token = create_access_token(
        data={"sub": request.new_username, "type": "access"}
    )
    
    return {
        "message": "Username updated successfully.",
        "access_token": new_token,
        "expires_in_minutes": JWT_ACCESS_TOKEN_EXPIRE_MINUTES,
    }


@router.post("/change-email")
async def change_email(
    request: ChangeEmailRequest,
    token_payload: dict = Depends(verify_jwt_token)
):
    """
    Change the email address for the currently authenticated user.
    """
    username = token_payload.get("sub")
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload.",
        )
    
    success = auth_service.change_email(
        username, request.new_email, request.password
    )
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid password.",
        )
    
    return {"message": "Email updated successfully."}

@router.post("/notifications")
async def toggle_notifications(
    request: ChangeNotificationsRequest,
    token_payload: dict = Depends(verify_jwt_token)
):
    """
    Toggle notifications for the currently authenticated user.
    """
    username = token_payload.get("sub")
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload.",
        )
    
    success = auth_service.toggle_notifications(username, request.enabled)
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to update notification preferences.",
        )
    
    return {"message": "Notification preferences updated successfully."}
