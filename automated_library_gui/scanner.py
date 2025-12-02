import cv2
from pyzbar import pyzbar

def scan_barcode_from_camera(timeout_seconds=10):
    """
    Try to scan barcode using pyzbar + OpenCV. If pyzbar or native zbar loader fails,
    this function will raise an Exception with a helpful message. Caller should handle it.
    """
    try:
        import cv2
    except Exception as e:
        raise Exception("OpenCV not available: " + str(e))
    try:
        from pyzbar import pyzbar
    except Exception as e:
        # pyzbar may fail to load native zbar (libzbar / cdll) — raise clear message
        raise Exception("pyzbar / zbar native library not loaded: " + str(e))
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        raise Exception("Could not open webcam")
    import time
    start = time.time()
    code = None
    while time.time() - start < timeout_seconds:
        ret, frame = cap.read()
        if not ret:
            break
        barcodes = pyzbar.decode(frame)
        for b in barcodes:
            code = b.data.decode('utf-8')
            break
        cv2.imshow("Scan - Press q to cancel", frame)
        if cv2.waitKey(1) & 0xFF == ord('q') or code:
            break
    cap.release()
    try:
        cv2.destroyAllWindows()
    except Exception:
        pass
    return code
