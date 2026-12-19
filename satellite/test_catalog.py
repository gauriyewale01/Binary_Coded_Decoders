from src.config import load_config
from src.copernicus import get_access_token, search_scenes

config = load_config()
bbox = config["bbox"]
dates = config["dates"]

token = get_access_token()
for label, start, end in [
    ("BEFORE", dates["BEFORE_FROM"], dates["BEFORE_TO"]),
    ("AFTER", dates["AFTER_FROM"], dates["AFTER_TO"]),
]:
    scenes = search_scenes(token, bbox, start, end)
    print(f"\n{label}: {len(scenes)} catalogue candidates")
    for s in scenes[:15]:
        print(
            f"{s['date']} | cloud={s['cloud_cover']}% | "
            f"platform={s['platform']} | id={s['id']}"
        )
