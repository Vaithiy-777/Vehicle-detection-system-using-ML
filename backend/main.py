from fastapi import FastAPI, Depends
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List
from datetime import datetime
import os

from .database import get_db, VehicleLog
from .detector import generate_frames, set_mode, get_mode

app = FastAPI(title="Vehicle Detection System")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class LogResponse(BaseModel):
    id: int
    plate_number: str
    vehicle_type: str
    timestamp: datetime
    log_type: str

    class Config:
        from_attributes = True

class ModeRequest(BaseModel):
    mode: str

@app.get("/api/logs", response_model=List[LogResponse])
def get_logs(db: Session = Depends(get_db), limit: int = 20):
    logs = db.query(VehicleLog).order_by(VehicleLog.timestamp.desc()).limit(limit).all()
    return logs

@app.get("/api/logs/search", response_model=List[LogResponse])
def search_logs(q: str, db: Session = Depends(get_db)):
    logs = db.query(VehicleLog).filter(VehicleLog.plate_number.ilike(f"%{q}%")).order_by(VehicleLog.timestamp.desc()).all()
    return logs

@app.get("/api/mode")
def fetch_mode():
    return {"mode": get_mode()}

@app.post("/api/mode")
def update_mode(request: ModeRequest):
    set_mode(request.mode)
    return {"status": "success", "mode": get_mode()}

@app.get("/video_feed")
def video_feed():
    return StreamingResponse(generate_frames(), media_type="multipart/x-mixed-replace; boundary=frame")

frontend_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend")
if os.path.exists(frontend_path):
    app.mount("/", StaticFiles(directory=frontend_path, html=True), name="frontend")

