
import qrcode
from pathlib import Path

# Your laptop's Wi-Fi IP address
BASE_URL = "http://10.57.79.134:5000"

# QR code folder
QR_FOLDER = Path("static/qr_codes")
QR_FOLDER.mkdir(parents=True, exist_ok=True)

# Generate QR codes for 10 tables
for table_number in range(1, 11):

    # Unique URL for each table
    url = f"{BASE_URL}/?table={table_number}"

    # Create QR code
    qr = qrcode.QRCode(
        version=1,
        box_size=10,
        border=4
    )

    qr.add_data(url)
    qr.make(fit=True)

    # Create QR image
    image = qr.make_image(
        fill_color="black",
        back_color="white"
    )

    # Save image
    file_path = QR_FOLDER / f"table_{table_number}.png"
    image.save(file_path)

    print(f"Created QR code for Table {table_number}")

print("\nAll 10 QR codes created successfully!")
