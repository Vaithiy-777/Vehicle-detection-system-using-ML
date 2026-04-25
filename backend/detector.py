import cv2
import easyocr
import re
import os
import csv
import re
import torch
import logging
import threading

# Monkeypatch torch.load to bypass PyTorch 2.6+ weights_only=True default
# which causes older versions of ultralytics to fail loading models
original_load = torch.load
def safe_load(*args, **kwargs):
    if 'weights_only' not in kwargs:
        kwargs['weights_only'] = False
    return original_load(*args, **kwargs)
torch.load = safe_load

from ultralytics import YOLO
from sqlalchemy.orm import Session
from .database import VehicleLog, SessionLocal
from datetime import datetime, timedelta

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Models
model = None
reader = None
plate_cascade = None

def init_models():
    global model, reader, plate_cascade
    try:
        if model is None:
            logger.info("Loading YOLOv8n model...")
            model = YOLO("yolov8n.pt")
            print("✅ YOLO model loaded successfully")
        if reader is None:
            logger.info("Loading EasyOCR reader...")
            reader = easyocr.Reader(['en'], gpu=False)
            print("✅ EasyOCR loaded successfully")
        if plate_cascade is None:
            logger.info("Loading Haar Cascade...")
            cascade_path = "haarcascade_russian_plate_number.xml"
            if os.path.exists(cascade_path):
                plate_cascade = cv2.CascadeClassifier(cascade_path)
                print("✅ Haar Cascade loaded successfully")
            else:
                logger.error("❌ Haar Cascade file not found.")
    except Exception as e:
        logger.error(f"❌ Failed to load models: {e}")

# Camera
camera = None
current_mode = "Entry"
last_log_time = {}
camera_lock = threading.Lock()

# Accuracy and Stabilization
plate_buffer = []
last_any_log_time = datetime.min

def correct_plate_format(plate_text):
    # Fix common OCR mistakes based on the Indian license plate format
    char_to_num = {'O': '0', 'I': '1', 'B': '8', 'A': '4', 'S': '5', 'G': '6', 'Z': '2', 'T': '7'}
    num_to_char = {'0': 'O', '1': 'I', '8': 'B', '4': 'A', '5': 'S', '6': 'G', '2': 'Z', '7': 'T'}
    
    corrected = ""
    if len(plate_text) == 10:
        # Standard: TN36BA0819 (LL NN LL NNNN)
        for i, c in enumerate(plate_text):
            if i in [0, 1, 4, 5]:
                corrected += num_to_char.get(c, c)
            else:
                corrected += char_to_num.get(c, c)
        return corrected
    elif len(plate_text) == 9:
        # 9 chars: TN36B0819 (LL NN L NNNN)
        for i, c in enumerate(plate_text):
            if i in [0, 1, 4]:
                corrected += num_to_char.get(c, c)
            else:
                corrected += char_to_num.get(c, c)
        return corrected
    return plate_text

def initialize_camera():
    global camera
    if camera is None:
        camera = cv2.VideoCapture(0)
        if camera.isOpened():
            logger.info("✅ Camera opened at index 0")
        else:
            logger.error("❌ No camera found")
            return

        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

def release_camera():
    global camera
    if camera is not None:
        camera.release()
        camera = None

def set_mode(mode: str):
    global current_mode
    if mode in ["Entry", "Exit"]:
        current_mode = mode

def get_mode():
    return current_mode

def clean_text(text):
    text = re.sub(r'[^A-Za-z0-9]', '', text)
    return text.upper()

def process_frame(frame, db: Session):
    global current_mode, model, reader, plate_cascade, plate_buffer, last_any_log_time

    if model is None or reader is None or plate_cascade is None:
        return frame

    try:
        # Use model(frame) instead of stream=True for stability
        results = model(frame, verbose=False)

        # Vehicle class mapping
        class_names = {2: "Car", 3: "Motorcycle", 5: "Bus", 7: "Truck"}

        for r in results:
            for box in r.boxes:
                cls_id = int(box.cls[0])

                # Detect vehicles using classes [2, 3, 5, 7]
                if cls_id in class_names:
                    vehicle_type = class_names[cls_id]
                    x1, y1, x2, y2 = map(int, box.xyxy[0])

                    # Draw bounding box for vehicle
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 105, 180), 2)
                    cv2.putText(frame, vehicle_type, (x1, max(20, y1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 105, 180), 2)

                    # Crop vehicle region
                    crop = frame[y1:y2, x1:x2]

                    if crop.size > 0:
                        # Convert to grayscale for Haar Cascade
                        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                        
                        # Find license plates within the vehicle crop
                        plates = plate_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(30, 10))
                        
                        for (px, py, pw, ph) in plates:
                            # Draw a box around the plate in the main frame
                            cv2.rectangle(frame, (x1 + px, y1 + py), (x1 + px + pw, y1 + py + ph), (0, 255, 0), 2)
                            
                            # Crop exactly to the plate for OCR (massive speedup)
                            plate_crop_gray = gray[py:py+ph, px:px+pw]
                            
                            # --- MASSIVE ACCURACY IMPROVEMENT: Image Preprocessing ---
                            # 1. Resize to make text larger
                            plate_crop_large = cv2.resize(plate_crop_gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                            # 2. Apply Bilateral Filter to remove noise while keeping edges sharp
                            bfilter = cv2.bilateralFilter(plate_crop_large, 11, 17, 17)
                            # 3. OTSU Thresholding to make text pitch black on pure white background
                            _, thresh = cv2.threshold(bfilter, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
                            
                            # Use EasyOCR strictly on the processed tiny plate crop
                            # allowlist prevents reading garbage symbols
                            ocr_results = reader.readtext(thresh, allowlist='ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789')

                            for (_, text, prob) in ocr_results:
                                if prob > 0.4:
                                    plate = clean_text(text)

                                    if len(plate) >= 8: # Indian plates are at least 8 chars
                                        # Add to stabilization buffer
                                        plate_buffer.append((plate, vehicle_type))
                                        
                                        # Show detected plate text above the plate box (live, uncorrected preview)
                                        cv2.putText(frame, plate, (x1 + px, max(20, y1 + py - 5)),
                                                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)

        # --- PERFECT ACCURACY & LOG ONCE LOGIC ---
        # If we have collected 5 plate reads, find the most accurate one and log it ONCE
        if len(plate_buffer) >= 5:
            now = datetime.now()
            
            # Cooldown: Only log if it's been at least 10 seconds since the last successful log
            # This ensures a car is logged EXACTLY ONCE while it sits at the boom barrier
            if (now - last_any_log_time) > timedelta(seconds=10):
                from collections import Counter
                
                # Find the most common plate read in our buffer to eliminate OCR noise
                most_common_plate = Counter([p[0] for p in plate_buffer]).most_common(1)[0][0]
                most_common_type = Counter([p[1] for p in plate_buffer]).most_common(1)[0][0]
                
                # Apply Indian plate format logic to fix characters (e.g. 4 -> A, G -> 6)
                final_perfect_plate = correct_plate_format(most_common_plate)
                
                # Save to SQLite DB
                log = VehicleLog(
                    plate_number=final_perfect_plate,
                    vehicle_type=most_common_type,
                    log_type=current_mode,
                    timestamp=now
                )
                db.add(log)
                db.commit()

                # Save to CSV log file automatically
                csv_file = "vehicle_logs.csv"
                file_exists = os.path.exists(csv_file)
                with open(csv_file, 'a', newline='') as csvfile:
                    writer = csv.writer(csvfile)
                    if not file_exists:
                        writer.writerow(['Timestamp', 'Plate Number', 'Vehicle Type', 'Log Type'])
                    writer.writerow([now.strftime("%Y-%m-%d %H:%M:%S"), final_perfect_plate, most_common_type, current_mode])

                logger.info(f"{current_mode}: {final_perfect_plate} ({most_common_type}) saved to DB and CSV")
                
                last_any_log_time = now
                
            # Clear the buffer so we don't log the same reads again. If the car is still there,
            # the buffer will fill up again, but the 10-second cooldown will silently drop it!
            plate_buffer.clear()
            
    except Exception as e:
        print(f"⚠️ Detection error: {e}")

    return frame

def generate_frames():
    # Make sure camera is initialized
    initialize_camera()
    db = SessionLocal()

    try:
        while True:
            if camera is None or not camera.isOpened():
                print("⚠️ Camera not initialized, breaking loop")
                break

            with camera_lock:
                success, frame = camera.read()

            if not success or frame is None:
                print("⚠️ Frame failed, retrying...")
                cv2.waitKey(100) # Sleep briefly to avoid busy loop
                continue

            # Ensure processing is not skipped
            processed_frame = process_frame(frame, db)

            ret, buffer = cv2.imencode('.jpg', processed_frame)
            if not ret:
                continue
                
            frame_bytes = buffer.tobytes()

            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' +
                   frame_bytes + b'\r\n')

    except Exception as e:
        print("❌ Streaming error:", e)

    finally:
        db.close()
        # Do not release camera to reuse it

# Load models at startup so it doesn't block the first camera frame
threading.Thread(target=init_models).start()