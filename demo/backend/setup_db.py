"""Optional interactive DB setup. Password isn't echoed or stored in source code."""
from getpass import getpass
from pathlib import Path
from urllib.parse import quote, urlencode

root = Path(__file__).resolve().parent
print("\nFloodLab — cau hinh PostgreSQL / Supabase")
print("Ban co the bo qua cau hinh nay de chay che do DEMO.\n")
host = input("DB host: ").strip()
if not host:
    print("Da huy. Chay run_windows.bat de xem demo.")
    raise SystemExit(0)
port = input("DB port [5432]: ").strip() or "5432"
username = input("DB user [postgres]: ").strip() or "postgres"
password = getpass("DB password (an khi nhap): ")
database = input("DB name [postgres]: ").strip() or "postgres"
sslmode = input("SSL [require]: ").strip() or "require"
if not port.isdigit():
    print("Port khong hop le.")
    raise SystemExit(1)
url = f"postgresql://{quote(username, safe='')}:{quote(password, safe='')}@{host}:{port}/{quote(database, safe='')}?{urlencode({'sslmode': sslmode})}"
out = root / '.env'
if out.exists():
    reply = input(".env da ton tai. Ghi de? [y/N]: ").strip().lower()
    if reply not in ('y', 'yes'):
        print("Khong thay doi file .env")
        raise SystemExit(0)
out.write_text("# Local private configuration. DO NOT SHARE or commit.\nDATABASE_URL=" + url + "\n", encoding="utf-8")
print("Da luu .env an toan trong may. Khoi dong lai server de ap dung.")
