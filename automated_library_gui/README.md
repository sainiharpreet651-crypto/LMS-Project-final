# Automated Library GUI

## How to Run the Project

1. Create and activate a Python virtualenv.
2. pip install -r requirements.txt
   - If pyzbar fails with libzbar errors on Windows, install ZBar (e.g., from conda-forge) or use the manual ISBN fallback in the UI.
3. python db_init.py   # creates DB and seeds default users and books
4. python main.py      # GUI mode
   or python main.py --console  # headless summary

## Default Credentials

- admin / adminpass
- alice / alicepass

## Notes

- Barcode scanning requires a webcam; press 'q' to cancel scanning window.
- ML modules are simple baselines; replace with production models as needed.
