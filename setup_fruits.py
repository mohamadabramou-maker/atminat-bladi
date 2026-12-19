from app import CATALOG, CITIES, DB_PATH, init_db

if __name__ == "__main__":
    init_db()
    print(f"DB ready: {DB_PATH} ({len(CITIES)} cities, {len(CATALOG)} items)")
