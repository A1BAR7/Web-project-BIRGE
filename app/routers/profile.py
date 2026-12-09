"""Private student card and saved mascot outfit."""

from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.database import DatabaseSession
from app.dependencies import CurrentUser
from app.models import StudentProfile


router = APIRouter(prefix='/api/profile', tags=['Student profile'])

CardText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120,
                                             pattern=r'^[^\x00-\x1f\x7f]*$')]
Layer = Annotated[int, Field(strict=True, ge=1, le=4)]


class Outfit(BaseModel):
    model_config = ConfigDict(extra='forbid')

    hat: Layer | None = 2
    clothes: Layer | None = 1
    shoes: Layer | None = 1
    acc: Annotated[int, Field(strict=True, ge=1, le=3)] | None = None

    @field_validator('acc', mode='before')
    @classmethod
    def remove_legacy_headphones(cls, value):
        return None if type(value) is int and value == 4 else value


class ProfileData(BaseModel):
    model_config = ConfigDict(extra='forbid', from_attributes=True)

    full_name: CardText = ''
    faculty: CardText = ''
    major: CardText = ''
    year: Annotated[int, Field(strict=True, ge=1, le=10)] | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32,
                                              pattern=r'^[0-9+() .-]*$')] = ''
    instagram: Annotated[str, StringConstraints(strip_whitespace=True, max_length=31,
                                                  pattern=r'^(?:@?[A-Za-z0-9_.]{1,30})?$')] = ''
    student_id: Annotated[str, StringConstraints(strip_whitespace=True,
                                                   pattern=r'^(?:[0-9]{1,20})?$')] = ''
    outfit: Outfit = Field(default_factory=Outfit)


class ProfileUpdate(ProfileData):
    faculty: Literal['', 'SITAM', 'SSBL', 'EDU'] = ''


@router.get('', response_model=ProfileData)
def get_profile(user: CurrentUser, db: DatabaseSession):
    profile = db.get(StudentProfile, user.id)
    return profile or ProfileData()


@router.put('', response_model=ProfileData)
def put_profile(body: ProfileUpdate, user: CurrentUser, db: DatabaseSession):
    # An outfit save and a card edit can run independently. Only replace supplied fields.
    if not body.model_fields_set:
        return get_profile(user, db)
    insert = sqlite_insert if db.get_bind().dialect.name == 'sqlite' else pg_insert
    statement = insert(StudentProfile).values(user_id=user.id, **body.model_dump())
    statement = statement.on_conflict_do_update(
        index_elements=[StudentProfile.user_id],
        set_={field: statement.excluded[field] for field in body.model_fields_set},
    ).returning(StudentProfile)
    profile = db.scalars(statement).one()
    result = ProfileData.model_validate(profile)
    db.commit()
    return result
