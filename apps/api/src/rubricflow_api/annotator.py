from fastapi import APIRouter

from rubricflow_api.dependencies import AnnotatorUser
from rubricflow_api.schemas import UserResponse

router = APIRouter(prefix="/annotator", tags=["annotator"])


@router.get("/me", response_model=UserResponse)
def annotator_profile(user: AnnotatorUser):
    return user
