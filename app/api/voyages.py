"""Ships and saved voyages of the logged-in user."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import exists, select, update
from sqlalchemy.orm import joinedload

from app.api.auth import CurrentUser, Db, owned
from app.api.errors import api_errors
from app.api.schemas import RouteAnalysisRequest, RouteETARequest
from app.db.models import Ship, Voyage, VoyageCheck, utcnow
from app.ml.eta.dynamic_eta_pipeline import predict_route_eta_and_fuel
from app.services.route_signature import verify_route

router = APIRouter(tags=["voyages"])
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Limit = Annotated[int, Query(ge=1, le=100)]
BeforeId = Annotated[Optional[int], Query(description="Return items older than this id (next page)")]
CHARACTERISTICS = ("dwt", "power_kw", "draft_m", "breadth_m", "vessel_max_speed_knots")
NEXT_STATUSES = {"planned": {"active", "cancelled"}, "active": {"completed", "cancelled"}}


class ShipRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    vessel_type: str
    dwt: Optional[Positive] = None
    power_kw: Optional[Positive] = None
    draft_m: Optional[Positive] = None
    breadth_m: Optional[Positive] = None
    vessel_max_speed_knots: Optional[Positive] = None
    max_wave_height_m: Optional[Positive] = Field(default=None, description="Operating limit for the risk assessment")
    max_wind_speed_ms: Optional[Positive] = Field(default=None, description="Operating limit for the risk assessment")

    _vessel_type = field_validator("vessel_type")(RouteETARequest.validate_vessel_type.__func__)


class ShipResponse(ShipRequest):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


class VoyageRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    ship_id: int
    route: RouteAnalysisRequest = Field(description="voyage_id, route_signature, coordinates and total_distance_km "
                                                    "of a route, exactly as POST /route/plan returned them")
    departure_time: datetime = Field(description="ISO 8601; UTC when no offset is given")
    speed_knots: Optional[Positive] = None

    @field_validator("departure_time")
    @classmethod
    def as_utc(cls, v: datetime) -> datetime:
        v = v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v.astimezone(timezone.utc)
        if not 2000 <= v.year <= 2100:
            raise ValueError("departure_time must be between the years 2000 and 2100")
        return v


class VoyageSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    ship: ShipResponse
    status: str
    total_distance_km: float
    planned_speed_knots: Optional[float]
    departure_time: datetime
    eta_hours: float
    fuel_consumption_tonnes: Optional[float]
    created_at: datetime
    last_checked_at: Optional[datetime]
    next_check_at: Optional[datetime]
    risk_level: str = Field(description="Latest weather risk from monitoring: unknown, low, moderate, high or severe")


class VoyageDetail(VoyageSummary):
    coordinates: List[List[float]]


class StatusUpdate(BaseModel):
    status: Literal["active", "completed", "cancelled"]


class CheckResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    scheduled_for: datetime
    checked_at: datetime
    succeeded: bool
    risk_level: str
    alert: bool = Field(description="The risk rose to high or severe")
    weather_status: Optional[str]
    risk: Optional[Dict[str, Any]]


def _newest(query, model, before_id: Optional[int], limit: int):
    if before_id is not None:
        query = query.where(model.id < before_id)
    return query.order_by(model.id.desc()).limit(limit)


@router.post("/ships", response_model=ShipResponse, status_code=201)
def create_ship(body: ShipRequest, user: CurrentUser, db: Db):
    ship = Ship(owner_id=user.id, **body.model_dump())
    db.add(ship)
    db.commit()
    return ship


@router.get("/ships", response_model=List[ShipResponse])
def list_ships(user: CurrentUser, db: Db, limit: Limit = 50, before_id: BeforeId = None):
    return db.scalars(_newest(select(Ship).where(Ship.owner_id == user.id), Ship, before_id, limit)).all()


@router.get("/ships/{ship_id}", response_model=ShipResponse)
def get_ship(ship_id: int, user: CurrentUser, db: Db):
    return owned(db, Ship, ship_id, user)


@router.put("/ships/{ship_id}", response_model=ShipResponse)
def replace_ship(ship_id: int, body: ShipRequest, user: CurrentUser, db: Db):
    """ETA and fuel of voyages saved earlier do not change; new limits apply from the next weather check."""
    ship = owned(db, Ship, ship_id, user, write=True)
    for name, value in body.model_dump().items():
        setattr(ship, name, value)
    db.commit()
    return ship


@router.delete("/ships/{ship_id}", status_code=204)
def delete_ship(ship_id: int, user: CurrentUser, db: Db) -> None:
    ship = owned(db, Ship, ship_id, user, write=True)
    if db.scalar(select(exists().where(Voyage.ship_id == ship_id))):
        raise HTTPException(status.HTTP_409_CONFLICT, "This ship has voyages and cannot be deleted.")
    db.delete(ship)
    db.commit()


@router.post("/voyages", response_model=VoyageDetail, status_code=201)
def create_voyage(body: VoyageRequest, user: CurrentUser, db: Db):
    """Save a planned route as a voyage. ETA and fuel are calculated from the ship's data."""
    ship = owned(db, Ship, body.ship_id, user, write=True)
    route = body.route
    coordinates = [(float(lon), float(lat)) for lon, lat in route.coordinates]
    if not verify_route(route.route_signature, route.voyage_id, coordinates, route.total_distance_km):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "This route does not match a route planned by this server. Plan the route again.")
    with api_errors("Voyage"):
        result = predict_route_eta_and_fuel(
            route_coordinates=coordinates, total_distance_km=route.total_distance_km, vessel_type=ship.vessel_type,
            speed_knots=body.speed_knots, departure_time=body.departure_time,
            vessel_characteristics={name: getattr(ship, name) for name in CHARACTERISTICS})
        voyage = Voyage(
            owner_id=user.id, ship=ship, name=body.name, coordinates=[list(c) for c in coordinates],
            total_distance_km=route.total_distance_km, planned_speed_knots=body.speed_knots,
            departure_time=body.departure_time, eta_hours=result["eta_hours"],
            fuel_consumption_tonnes=result["fuel_consumption_tonnes"])
        db.add(voyage)
        db.commit()
    return voyage


@router.get("/voyages", response_model=List[VoyageSummary])
def list_voyages(user: CurrentUser, db: Db, limit: Limit = 50, before_id: BeforeId = None,
                 status: Optional[Literal["planned", "active", "completed", "cancelled"]] = None):
    """The user's voyages, newest first, without their coordinates."""
    query = select(Voyage).where(Voyage.owner_id == user.id).options(joinedload(Voyage.ship))
    if status:
        query = query.where(Voyage.status == status)
    return db.scalars(_newest(query, Voyage, before_id, limit)).all()


@router.get("/voyages/{voyage_id}", response_model=VoyageDetail)
def get_voyage(voyage_id: int, user: CurrentUser, db: Db):
    return owned(db, Voyage, voyage_id, user)


@router.patch("/voyages/{voyage_id}", response_model=VoyageSummary)
def change_status(voyage_id: int, body: StatusUpdate, user: CurrentUser, db: Db):
    """Start ("active", which also starts weather monitoring), complete or cancel a voyage."""
    voyage = owned(db, Voyage, voyage_id, user, write=True)
    old = voyage.status
    allowed = body.status in NEXT_STATUSES.get(old, ())
    # The WHERE clause lets only one of two simultaneous changes win.
    if not allowed or not db.execute(
            update(Voyage).where(Voyage.id == voyage_id, Voyage.status == old)
            .values(status=body.status, next_check_at=utcnow() if body.status == "active" else None)).rowcount:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A voyage that is {old} cannot become {body.status}.")
    db.commit()
    db.refresh(voyage)
    return voyage


@router.get("/voyages/{voyage_id}/checks", response_model=List[CheckResponse])
def list_checks(voyage_id: int, user: CurrentUser, db: Db, limit: Limit = 50, before_id: BeforeId = None,
                alerts_only: bool = False):
    """Results of the voyage's weather checks, newest first."""
    owned(db, Voyage, voyage_id, user)
    query = select(VoyageCheck).where(VoyageCheck.voyage_id == voyage_id)
    if alerts_only:
        query = query.where(VoyageCheck.alert)
    return db.scalars(_newest(query, VoyageCheck, before_id, limit)).all()
