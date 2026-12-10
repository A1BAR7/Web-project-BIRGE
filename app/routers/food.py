from decimal import Decimal
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import ValidationError
from app.database import DatabaseSession
from app.dependencies import get_current_admin_user
from app.food_schemas import FoodCreate, FoodRead, FoodUpdate
from app.models import FoodItem, FoodPhoto
from app.services import food
from app.services.core import get_or_404

router = APIRouter(prefix='/food', tags=['Däm'])

@router.get('', response_model=list[FoodRead])
def list_items(db: DatabaseSession, canteen: str | None = Query(None, max_length=100),
               category: str | None = Query(None, max_length=80),
               search: str | None = Query(None, max_length=100),
               min_price: Decimal | None = Query(None, ge=0, allow_inf_nan=False),
               max_price: Decimal | None = Query(None, ge=0, allow_inf_nan=False)):
    return food.list_food(db, canteen, category, search, min_price, max_price)


admin = [Depends(get_current_admin_user)]


@router.post('', response_model=FoodRead, status_code=201, dependencies=admin)
def create_item(body: FoodCreate, db: DatabaseSession):
    return food.create_food(db, body)


def photo_details(schema, details):
    try:
        return schema.model_validate_json(details)
    except ValidationError:
        raise HTTPException(422, 'Invalid food details') from None


@router.post('/with-photo', response_model=FoodRead, status_code=201, dependencies=admin)
def create_with_photo(db: DatabaseSession, details: str = Form(..., max_length=4096),
                      photo: UploadFile = File(...)):
    return food.create_food(db, photo_details(FoodCreate, details), food.uploaded_photo(photo))


@router.patch('/{food_id}/with-photo', response_model=FoodRead, dependencies=admin)
def update_with_photo(food_id: int, db: DatabaseSession, details: str = Form(..., max_length=4096),
                      photo: UploadFile = File(...)):
    return food.update_food(db, food_id, photo_details(FoodUpdate, details), food.uploaded_photo(photo))


@router.get('/{food_id}/photo')
def get_photo(food_id: int, db: DatabaseSession):
    photo = get_or_404(db, FoodPhoto, food_id)
    return Response(photo.data, media_type=photo.content_type, headers={'Cache-Control': 'no-store'})


@router.get('/{food_id}', response_model=FoodRead)
def get_item(food_id: int, db: DatabaseSession):
    return get_or_404(db, FoodItem, food_id)


@router.patch('/{food_id}', response_model=FoodRead, dependencies=admin)
def update_item(food_id: int, body: FoodUpdate, db: DatabaseSession):
    return food.update_food(db, food_id, body)


@router.delete('/{food_id}', status_code=204, dependencies=admin)
def delete_item(food_id: int, db: DatabaseSession):
    food.remove_food(db, food_id)
    # Menu photographs are shared assets, not owned uploads. Keep them for other records.
    return Response(status_code=204)
