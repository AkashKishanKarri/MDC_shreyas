import pytesseract
from PIL import Image
from models import DAYS, TIME_SLOTS, default_timetable


def parse_timetable(image_path: str) -> dict:
    timetable = default_timetable()

    try:
        from PIL import Image
        import pytesseract

        img = Image.open(image_path)
        text = pytesseract.image_to_string(img)

        lines = text.split("\n")

        for line in lines:
            line = line.strip().lower()

            for day in DAYS:
                if day.lower() in line:

                    # Only mark busy if actual subject-like content exists
                    words = line.split()

                    if len(words) > 2:  # avoid noise
                        for slot in TIME_SLOTS:
                            timetable[day][slot] = "Occupied"

        return timetable

    except Exception as e:
        print("[OCR ERROR]:", e)
        return default_timetable()