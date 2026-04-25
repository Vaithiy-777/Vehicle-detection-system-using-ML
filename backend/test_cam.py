import cv2

for i in range(5):
    cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
    print(f"Trying camera index {i}...")

    if cap.isOpened():
        print(f"✅ Camera works at index {i}")
        
        while True:
            ret, frame = cap.read()
            if not ret:
                print("❌ Failed to read frame")
                break

            cv2.imshow("Camera Test", frame)

            if cv2.waitKey(1) == 27:
                break

        cap.release()
        cv2.destroyAllWindows()
        break
    else:
        print(f"❌ Camera index {i} not working")