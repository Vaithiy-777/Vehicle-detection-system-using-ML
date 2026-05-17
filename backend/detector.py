import cv2
import easyocr
import re
import os
import csv
import re
import torch
import logging
import threading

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
            logger.info("Loading YOLOv8s model...")
            model = YOLO("yolov8s.pt")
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

camera = None
current_mode = "Entry"
last_log_time = {}
camera_lock = threading.Lock()

plate_buffer = []
last_any_log_time = datetime.min

def correct_plate_format(plate_text):
    char_to_num = {'O': '0', 'I': '1', 'B': '8', 'A': '4', 'S': '5', 'G': '6', 'Z': '2', 'T': '7'}
    num_to_char = {'0': 'O', '1': 'I', '8': 'B', '4': 'A', '5': 'S', '6': 'G', '2': 'Z', '7': 'T'}
    
    corrected = ""
    if len(plate_text) >= 9:
        # Assuming format: State(2 chars) District(2 nums) Series(1-2 chars) Number(4 nums)
        # We will iterate backwards to be safer about the last 4 digits being numbers
        rev_plate = plate_text[::-1]
        rev_corrected = ""
        for i, c in enumerate(rev_plate):
            if i < 4: # Last 4 are always numbers
                rev_corrected += char_to_num.get(c, c)
            elif i >= len(rev_plate) - 2: # First 2 are always characters
                rev_corrected += num_to_char.get(c, c)
            else:
                # Middle part: usually characters then numbers going backward (e.g., Number, Series, District, State)
                if len(plate_text) == 10 and i in [4, 5]: # For 10 chars, index 4,5 from back are letters (Series)
                    rev_corrected += num_to_char.get(c, c)
                elif len(plate_text) == 9 and i == 4: # For 9 chars, index 4 from back is a letter (Series)
                    rev_corrected += num_to_char.get(c, c)
                else: # District numbers
                    rev_corrected += char_to_num.get(c, c)
        corrected = rev_corrected[::-1]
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
        results = model(frame, verbose=False)

        class_names = {2: "Car", 3: "Motorcycle", 5: "Bus", 7: "Truck"}

        for r in results:
            for box in r.boxes:
                cls_id = int(box.cls[0])

                if cls_id in class_names:
                    vehicle_type = class_names[cls_id]
                    x1, y1, x2, y2 = map(int, box.xyxy[0])

                    cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 105, 180), 2)
                    cv2.putText(frame, vehicle_type, (x1, max(20, y1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 105, 180), 2)

                    crop = frame[y1:y2, x1:x2]

                    if crop.size > 0:
                        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                        
                        plates = plate_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(30, 10))
                        
                        for (px, py, pw, ph) in plates:
                            cv2.rectangle(frame, (x1 + px, y1 + py), (x1 + px + pw, y1 + py + ph), (0, 255, 0), 2)
                            
                            plate_crop_gray = gray[py:py+ph, px:px+pw]
                            
                            plate_crop_large = cv2.resize(plate_crop_gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                            bfilter = cv2.bilateralFilter(plate_crop_large, 11, 17, 17)
                            _, thresh = cv2.threshold(bfilter, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
                            
                            # Add morphological closing to join character parts
                            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
                            thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)
                            
                            ocr_results = reader.readtext(thresh, allowlist='ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789')

                            for (_, text, prob) in ocr_results:
                                if prob > 0.4:
                                    plate = clean_text(text)

                                    if len(plate) >= 8: # Indian plates are at least 8 chars
                                        plate_buffer.append((plate, vehicle_type))
                                        
                                        cv2.putText(frame, plate, (x1 + px, max(20, y1 + py - 5)),
                                                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)

        if len(plate_buffer) >= 5:
            now = datetime.now()
            
            if (now - last_any_log_time) > timedelta(seconds=10):
                from collections import Counter
                
                most_common_plate = Counter([p[0] for p in plate_buffer]).most_common(1)[0][0]
                most_common_type = Counter([p[1] for p in plate_buffer]).most_common(1)[0][0]
                final_perfect_plate = correct_plate_format(most_common_plate)
                
                log = VehicleLog(
                    plate_number=final_perfect_plate,
                    vehicle_type=most_common_type,
                    log_type=current_mode,
                    timestamp=now
                )
                db.add(log)
                db.commit()

                csv_file = "vehicle_logs.csv"
                file_exists = os.path.exists(csv_file)
                with open(csv_file, 'a', newline='') as csvfile:
                    writer = csv.writer(csvfile)
                    if not file_exists:
                        writer.writerow(['Timestamp', 'Plate Number', 'Vehicle Type', 'Log Type'])
                    writer.writerow([now.strftime("%Y-%m-%d %H:%M:%S"), final_perfect_plate, most_common_type, current_mode])

                logger.info(f"{current_mode}: {final_perfect_plate} ({most_common_type}) saved to DB and CSV")
                
                last_any_log_time = now
                
            plate_buffer.clear()
            
    except Exception as e:
        print(f"⚠️ Detection error: {e}")

    return frame

def generate_frames():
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

threading.Thread(target=init_models).start()