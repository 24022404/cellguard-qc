from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import auth, db, replay

router = APIRouter(prefix="/api/replay")


class ReplayIn(BaseModel):
    auto: bool | None = None
    cycle_hours: float | None = None


@router.get("")
def get_replay(user=Depends(auth.require_admin)):
    return replay.status()


@router.put("")
def put_replay(body: ReplayIn, user=Depends(auth.require_admin)):
    old = replay.status()
    try:
        replay.configure(body.auto, body.cycle_hours)
    except ValueError as e:
        raise HTTPException(400, str(e))
    new = replay.status()
    db.audit(user["username"], "settings", "replay", {"auto": old["auto"], "cycle_hours": old["cycle_hours"]},
             {"auto": new["auto"], "cycle_hours": new["cycle_hours"]})
    return new


@router.post("/reset")
def reset_now(user=Depends(auth.require_admin)):
    replay.reset_cycle(user["username"], "manual")
    return replay.status()
