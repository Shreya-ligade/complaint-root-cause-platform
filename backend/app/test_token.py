import jwt
from backend.app import config

token = input("Paste your login token here: ").strip()

try:
    data = jwt.decode(token, config.SECRET_KEY, algorithms=["HS256"])
    print("TOKEN VALID")
    print(data)
except Exception as e:
    print("TOKEN ERROR:", type(e).__name__, str(e))